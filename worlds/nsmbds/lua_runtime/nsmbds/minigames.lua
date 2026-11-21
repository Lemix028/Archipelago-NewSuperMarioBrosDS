-- Minigame owns different overlays.
local M = {}
local memory = require("nsmbds.memory")
local names = {"Lakitu Launch", "Wanted!", "Memory Match", "Trampoline Time",
    "Snowball Slalom", "Danger, Bob-omb! Danger!", "Whack-a-Monty", "Balloon Racing",
    "Which Wiggler?", "Hide and Boo Seek", "Puzzle Panel", "Coincentration",
    "Picture Poker", "Pair-a-Gone", "Mario's Slides", "Sort or 'Splode",
    "Bounce and Trounce", "Bob-omb Squad"}
local denied_sequence, message_until, denied_name = nil, 0, ""

function M.is_active()
    return _G.memory.read_u32_le(memory.to_domain_addr(0x02085990)) == 1
end

function M.draw(frame)
    if gui and gui.clearGraphics then gui.clearGraphics() end
    local addr = memory.to_domain_addr(0x02000EC0)
    if _G.memory.read_u32_le(addr) ~= 0x474D5041 then return end
    local seq = _G.memory.read_u32_le(addr + 96)
    if denied_sequence ~= nil and seq ~= denied_sequence then
        local index = _G.memory.read_u32_le(addr + 100)
        denied_name = names[index + 1] or "Minigame"
        message_until = frame + 240
    end
    denied_sequence = seq
    if frame < message_until and gui and gui.text then
        gui.text(4, 4, "Locked: " .. denied_name .. "\nFind its Minigame Pass in Archipelago.", "yellow", "black")
    end
end

return M
