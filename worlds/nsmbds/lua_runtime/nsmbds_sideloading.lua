-- =============================================================================
-- NSMBDS Archipelago Sideloading
-- Orchestrator Module
-- =============================================================================

-- Reload modules when the script is loaded again.
for k in pairs(package.loaded) do
    if k:find("^nsmbds%.") then
        package.loaded[k] = nil
    end
end

-- Load the shared helpers and feature modules.
local memory = require("nsmbds.memory")
local constants = require("nsmbds.constants")
local addresses = require("nsmbds.addresses")
local state = require("nsmbds.state")
local actors = require("nsmbds.actors")
local hooks = require("nsmbds.hooks")
local blocksanity = require("nsmbds.blocksanity")
local protection = require("nsmbds.protection")
local red_coins = require("nsmbds.red_coins")
local star_coins = require("nsmbds.star_coins")
require("nsmbds.notifications")
local hud = require("nsmbds.hud")
local emulator_feed = require("nsmbds.emulator_feed")
local traps = require("nsmbds.traps")
local runtime = require("nsmbds.runtime")
local minigames = require("nsmbds.minigames")
local profiler = require("nsmbds.profiler")
local profiling_enabled = profiler.is_enabled()
local context = state.context
local reported_ui_errors = {}

local function version_is_at_least(version, minimum)
    local major, minor, patch = version:match("^(%d+)%.(%d+)%.(%d+)$")
    local minimum_major, minimum_minor, minimum_patch = minimum:match("^(%d+)%.(%d+)%.(%d+)$")
    if not major or not minimum_major then return false end

    major, minor, patch = tonumber(major), tonumber(minor), tonumber(patch)
    minimum_major, minimum_minor, minimum_patch =
        tonumber(minimum_major), tonumber(minimum_minor), tonumber(minimum_patch)

    if major ~= minimum_major then return major > minimum_major end
    if minor ~= minimum_minor then return minor > minimum_minor end
    return patch >= minimum_patch
end

local function check_bizhawk_version()
    local detected_version = nil
    if client ~= nil then
        local ok, value = pcall(function()
            return client.getversion()
        end)
        if ok and value ~= nil then
            detected_version = tostring(value)
        end
    end

    local normalized_version = detected_version
        and detected_version:match("(%d+%.%d+%.%d+)")
        or nil
    if not normalized_version
        or not version_is_at_least(normalized_version, constants.MINIMUM_BIZHAWK_VERSION)
    then
        local warning = string.format(
            "NSMBDS WARNING: UNSUPPORTED BIZHAWK VERSION '%s' - MINIMUM REQUIRED: %s. "
                .. "CONTINUING, BUT THE RUNTIME MAY FAIL!",
            detected_version or "unknown",
            constants.MINIMUM_BIZHAWK_VERSION
        )
        local console_warning = "!!! " .. warning .. " !!!"
        for _ = 1, 10 do
            print(console_warning)
        end

        emulator_feed.push({
            segments = {
                {text = warning, color = "warning"},
            },
        })
    end
end

local function call_ui_safely(label, callback, ...)
    local ok, error_message = pcall(callback, ...)
    if not ok and not reported_ui_errors[label] then
        reported_ui_errors[label] = true
        print("NSMBDS " .. label .. " error: " .. tostring(error_message))
    end
end

emulator_feed.initialize()
check_bizhawk_version()
-- Reset ROM-native input control before the first frame update.
traps.disable_native_input()

-- Remove hooks that are only needed during gameplay.
local function disable_gameplay_observer_hooks()
    context.last_observed_lives = nil
end

-- Remove every hook owned by this script.
local function disable_all_hooks()
    traps.disable_native_input()
    disable_gameplay_observer_hooks()
end

-- Main per-frame update called by BizHawk.
local function sideloading_tick()
    local frame = emu and emu.framecount and emu.framecount() or 0
    if profiling_enabled then profiler.begin_frame(frame) end
    -- Stop gameplay features while no ROM is loaded.
    if not memory.is_rom_loaded() then
        disable_all_hooks()
        -- Remove visual traps immediately when leaving gameplay
        if gui and gui.clearGraphics then gui.clearGraphics() end
        context.is_initialized = false
        context.cached_player_object = nil
        if profiling_enabled then profiler.end_frame() end
        return
    end

    if not runtime.ensure_initialized() then
        if profiling_enabled then profiler.end_frame() end
        return
    end

    if minigames.is_active() then
        disable_all_hooks()
        context.cached_player_object = nil
        context.previous_frame_had_player = false
        context.last_observer_frame = nil
        context.gameplay_gate_frame = nil
        context.native_head_bonk_last_sequence = nil
        state.input_trap_state.active_player = nil
        traps.update_gameplay_state(false)
        call_ui_safely("Minigame HUD", minigames.draw, frame)
        call_ui_safely("emulator feed", emulator_feed.draw)
        if profiling_enabled then profiler.end_frame() end
        return
    end

    -- Clean up invalid mailbox events before reading new events.
    pcall(red_coins.clear_invalid_pending_red_coin_event)
    pcall(blocksanity.clear_invalid_pending_block_event)

    -- Drain events captured inside vanilla's collection call. Its counter can
    -- reach eight and reset before this frame's Lua callback runs.
    local red_ok, red_ready = pcall(red_coins.poll_native_red_coin_completion)
    if not red_ok or not red_ready then
        if not context.red_coin_native_error_reported then
            print("NSMBDS: Native Red Coin delivery failed: " .. tostring(red_ready)
                .. ". Regenerate the seed patch and cold-boot the new ROM.")
            context.red_coin_native_error_reported = true
        end
        disable_all_hooks()
        context.is_initialized = false
        if profiling_enabled then profiler.end_frame() end
        return
    end
    context.red_coin_native_error_reported = false

    -- Check for a lost life before refreshing the player state.
    pcall(protection.poll_life_insurance)

    -- Read Mario and the current actor list.
    local actor_profile = profiling_enabled and profiler.start_section() or nil
    local had_player_last_frame = context.previous_frame_had_player
    local should_scan_actors = had_player_last_frame or frame % 4 == 0
    local objects = {}
    local player = nil
    if should_scan_actors then
        objects = actors.get_active_objects()
        player = actors.find_player_object(objects, context.cached_player_object)
    end
    if profiling_enabled then profiler.finish_section("actor_scan", actor_profile) end
    local has_active_player = player ~= nil
    context.previous_frame_had_player = has_active_player
    context.cached_player_object = player
    state.input_trap_state.active_player = player
    traps.update_gameplay_state(has_active_player)

    if player ~= nil then
        state.input_trap_state.player_was_moving_up = _G.memory.read_s32_le(
            memory.to_domain_addr(player + constants.PLAYER_Y_VELOCITY_OFFSET)
        ) > 0
    else
        state.input_trap_state.player_was_moving_up = false
    end

    -- Drain the ROM ring even on the frame where Mario disappears. Each record
    -- already owns the hit-time course identity and remains valid in transit.
    local native_blocks_profile = profiling_enabled and profiler.start_section() or nil
    local blocks_ok, blocks_ready = pcall(blocksanity.observe_native_block_hits)
    if profiling_enabled then
        profiler.finish_section("native_block_drain", native_blocks_profile)
    end
    if not blocks_ok then
        if not context.block_error_reported then
            print("NSMBDS native block delivery failed: " .. tostring(blocks_ready))
            context.block_error_reported = true
        end
    elseif not blocks_ready then
        -- An old savestate can replace the new ARM9 code and ring in RAM.
        -- Fail closed instead of silently falling back to execution hooks.
        disable_all_hooks()
        context.is_initialized = false
        if profiling_enabled then profiler.end_frame() end
        return
    else
        context.block_error_reported = false
    end

    -- Reset observer state after a pause, rewind, or large frame jump.
    if context.last_observer_frame ~= nil
        and (frame <= context.last_observer_frame or frame > context.last_observer_frame + 5) then
        blocksanity.reset_block_observer_state()
        context.gameplay_gate_frame = nil
        context.native_head_bonk_last_sequence = nil
    end
    context.last_observer_frame = frame
    hooks.poll_native_head_bonk()

    -- Run observers and native hooks while Mario is in a level.
    if has_active_player then
        -- Vanilla normally commits these bits only after reaching a goal.
        -- Persist them at pickup time so deaths and manual exits cannot erase
        -- an Archipelago Star-Coin check.
        local star_coin_profile = profiling_enabled and profiler.start_section() or nil
        pcall(star_coins.commit_active_pickups)
        if profiling_enabled then
            profiler.finish_section("star_coin_persistence", star_coin_profile)
        end
        local blocksanity_profile = profiling_enabled and profiler.start_section() or nil
        pcall(blocksanity.observe_ground_pound_blocks, player)
        pcall(blocksanity.observe_block_bumps, objects)
        pcall(blocksanity.finalize_ground_pound_capture)
        if profiling_enabled then
            profiler.finish_section("blocksanity_observers", blocksanity_profile)
        end
    elseif had_player_last_frame then
        -- Mario left the level: stop gameplay-only effects and hooks.
        disable_gameplay_observer_hooks()
        blocksanity.reset_block_observer_state()
        if gui and gui.clearGraphics then gui.clearGraphics() end
    end

    -- Publish one queued Blocksanity event to the mailbox.
    pcall(blocksanity.publish_next_block_event)

    -- Apply incoming traps and draw the in-game UI.
    local traps_profile = profiling_enabled and profiler.start_section() or nil
    traps.poll_and_update_traps(has_active_player, player)
    if profiling_enabled then profiler.finish_section("trap_update", traps_profile) end

    -- Clear once before redrawing the complete AP HUD to avoid components
    -- erasing each other during large item deliveries.
    local hud_profile = profiling_enabled and profiler.start_section() or nil
    local hud_component_profile = profiling_enabled and profiler.start_section() or nil
    if gui and gui.clearGraphics then gui.clearGraphics() end
    if profiling_enabled then
        profiler.finish_section("hud_clear", hud_component_profile)
    end

    hud_component_profile = profiling_enabled and profiler.start_section() or nil
    local notification_snapshot = state.notification_state.capture_snapshot(false)
    pcall(state.notification_state.receive, notification_snapshot)
    if profiling_enabled then
        profiler.finish_section("notification_mailbox", hud_component_profile)
    end

    hud_component_profile = profiling_enabled and profiler.start_section() or nil
    call_ui_safely("protection HUD", hud.draw_protection_hud, notification_snapshot)
    if profiling_enabled then
        profiler.finish_section("protection_hud", hud_component_profile)
    end

    hud_component_profile = profiling_enabled and profiler.start_section() or nil
    call_ui_safely("notification HUD", state.notification_state.draw)
    if profiling_enabled then
        profiler.finish_section("notification_hud", hud_component_profile)
    end

    if has_active_player then
        hud_component_profile = profiling_enabled and profiler.start_section() or nil
        call_ui_safely("visual Trap renderer", state.input_trap_state.draw_visual_trap)
        if profiling_enabled then
            profiler.finish_section("visual_trap_hud", hud_component_profile)
        end

        hud_component_profile = profiling_enabled and profiler.start_section() or nil
        call_ui_safely("Trap status HUD", hud.draw_trap_status_hud)
        if profiling_enabled then
            profiler.finish_section("trap_status_hud", hud_component_profile)
        end
    end

    hud_component_profile = profiling_enabled and profiler.start_section() or nil
    call_ui_safely("emulator feed", emulator_feed.draw)
    if profiling_enabled then
        profiler.finish_section("emulator_feed_hud", hud_component_profile)
    end
    if profiling_enabled then
        profiler.finish_section("hud_rendering", hud_profile)
        profiler.end_frame()
    end
end

-- Forward the frame event to the main update function.
local function sideloading_frame_end()
    sideloading_tick()
end

-- Restore temporary effects and remove hooks when the script exits.
local function sideloading_exit()
    pcall(state.input_trap_state.restore_screen_rotation)
    pcall(state.input_trap_state.suspend_crazy_pixels)
    pcall(disable_all_hooks)
    pcall(star_coins.shutdown)
    pcall(emulator_feed.shutdown)
    if gui and gui.clearGraphics then gui.clearGraphics() end
end

event.onframeend(
    sideloading_frame_end,
    "nsmbds_sideloading_tick"
)
if event.onexit then
    event.onexit(
        sideloading_exit,
        "nsmbds_sideloading_exit"
    )
end
