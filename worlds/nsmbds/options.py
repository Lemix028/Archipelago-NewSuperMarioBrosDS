"""
New Super Mario Bros. DS - YAML Options
Player-facing settings exposed in the Archipelago YAML configuration file.
"""

from dataclasses import dataclass

from Options import Choice, DeathLink, DefaultOnToggle, OptionDict, OptionGroup, OptionSet, PerGameCommonOptions, Range, Toggle

from .locations import ACTIVE_STAR_COIN_COUNT
from .data.minigames import MINIGAME_KEYS, CHECK_TYPES, DIFFICULTIES
from .data.powerup_licenses import (
    FIRE_FLOWER_LICENSE,
    MUSHROOM_LICENSE,
    POWERUP_ITEM_LICENSES,
    TOUCHSCREEN_RESERVE_LICENSE,
)

ITEM_PLACEMENT_EXCLUDED = 0
ITEM_PLACEMENT_PROGRESSION = 1
ITEM_PLACEMENT_NON_PROGRESSION = 2


# =============================================================================
# 1. GOAL & LOCATION CHECK OPTIONS
# =============================================================================

class Goal(Choice):
    """
    Choose the victory condition.

    defeat_bowser:   Reach World 8 and defeat Bowser in World 8-Bowser's Castle. (Default)
    star_coin_hunt:  Collect the required number of Star Coins across the multiworld.
    world_tour:      Defeat all 9 Castle bosses.
    completionist:   Defeat all 9 Castle bosses AND collect all required Star Coins.
    """
    display_name = "Goal"
    option_defeat_bowser  = 0
    option_star_coin_hunt = 1
    option_world_tour     = 2
    option_completionist  = 3
    default = 0


class RequiredStarCoins(Range):
    """
    Relevant for 'Star Coin Hunt' and 'Completionist' goals.
    The number of Star Coins required for victory goal.
    You can set this to any target (e.g. 40, 80, 120) while keeping all 240 Star Coin check locations active!
    """
    display_name = "Required Star Coins"
    range_start = 30
    range_end   = ACTIVE_STAR_COIN_COUNT
    default     = 80

# =============================================================================
# 1.1 MINIGAMES CHECK OPTIONS
# =============================================================================

class Minigames(Toggle):
    """Add optional checks to selected single-player minigames."""
    display_name = "Minigames"


class MinigamePasses(DefaultOnToggle):
    """Lock each selected minigame behind its own Minigame Pass.

    Turn this off to start with the games unlocked and leave the Passes out of the item pool.
    """
    display_name = "Minigame Passes"


class MinigameSelection(OptionSet):
    """Select the supported singleplayer minigames.

    Warning: Snowball Slalom is very difficult to control in BizHawk.
    In Balloon Racing, hold M in BizHawk to simulate blowing without a physical microphone.
    """
    display_name = "Minigame Selection"
    valid_keys = MINIGAME_KEYS
    default = MINIGAME_KEYS


class MinigameChecks(OptionSet):
    """Choose tasks independently: entry (a first success and very easy check), performance (one good run/visit),
    collection (progress across completed attempts). All three give 54 checks with all 18 games.
    Each selected type adds one check per selected game.
    """
    display_name = "Minigame Checks"
    valid_keys = frozenset(CHECK_TYPES)
    default = frozenset(CHECK_TYPES)


class MinigameDifficulty(Choice):
    """Performance targets with distinct levels for every game.

    easy: A quick success while learning the controls.
    normal: A moderate challenge with some practice.
    hard: A demanding result requiring a strong run or more card-game wins.
    randomized: Randomized difficulty per minigame.
    """
    display_name = "Minigame Difficulty"
    option_easy = 0
    option_normal = 1
    option_hard = 2
    option_randomized = 3
    default = 1


class MinigameDifficultyPool(OptionSet):
    """Allowed per-game difficulties when Minigame Difficulty is randomized.
    """
    display_name = "Minigame Difficulty Pool"
    valid_keys = frozenset(DIFFICULTIES)
    default = valid_keys


class MinigameCollectionLength(Choice):
    """Sets how much progress you need for each Collection check.

    Progress adds up across attempts, such as points, wins or race finishes.
    Short has the lowest target, Normal the standard target and Long the highest.
    Long is still tried to be achievable in a reasonable time.
    """
    display_name = "Minigame Collection Length"
    option_short = 0
    option_normal = 1
    option_long = 2
    default = 0


class MinigameDifficultyOverrides(OptionDict):
    """Optional per-game Performance difficulty, e.g. {snowball_slalom: easy, wanted: hard}.
    Use game keys from minigame_selection and values easy, normal or hard.
    Overrides for supported games outside the selection are harmless.
    In randomized mode an override wins over the pool, including difficulties outside it.
    """
    display_name = "Minigame Difficulty Overrides"
    valid_keys = MINIGAME_KEYS


class MinigameItemPlacement(Choice):
    """Choose whether minigame check rewards may contain progression items."""
    display_name = "Minigame Item Placement"
    option_excluded = ITEM_PLACEMENT_EXCLUDED
    option_progression = ITEM_PLACEMENT_PROGRESSION
    option_non_progression = ITEM_PLACEMENT_NON_PROGRESSION
    default = ITEM_PLACEMENT_PROGRESSION


class RedCoinChecks(Toggle):
    """Include all 30 Red Coin Ring challenges across the world map as check locations."""
    display_name = "Red Coin Checks"
    default = 1


class OneUpBlockChecks(Toggle):
    """Include 1-Up Blocks across all levels as check locations."""
    display_name = "1-Up Block Checks"
    default = 0


class OneUpBlockItemPlacement(Choice):
    """
    Controls which items may be placed at enabled 1-Up Block checks.

    excluded:        Only filler or enabled traps; useful and progression items are forbidden.
    non_progression: Allow filler, useful items, and enabled traps, but no progression. (Default)
    progression:     Treat these checks as normal locations that may contain progression.
    """
    display_name = "1-Up Block Item Placement"
    option_excluded = ITEM_PLACEMENT_EXCLUDED
    option_progression = ITEM_PLACEMENT_PROGRESSION
    option_non_progression = ITEM_PLACEMENT_NON_PROGRESSION
    default = ITEM_PLACEMENT_NON_PROGRESSION


class Blocksanity(Toggle):
    """Include static and flying Coin/Power-up Blocks as Archipelago checks."""
    display_name = "Blocksanity"
    default = 0


class BlocksanityItemPlacement(Choice):
    """
    Controls which items may be placed at enabled Blocksanity checks.

    excluded:        Only filler or enabled traps; useful and progression items are forbidden.
    non_progression: Allow filler, useful items, and enabled traps, but no progression. (Default)
    progression:     Treat these checks as normal locations that may contain progression.
    """
    display_name = "Blocksanity Item Placement"
    option_excluded = ITEM_PLACEMENT_EXCLUDED
    option_progression = ITEM_PLACEMENT_PROGRESSION
    option_non_progression = ITEM_PLACEMENT_NON_PROGRESSION
    default = ITEM_PLACEMENT_NON_PROGRESSION


class BlocksanityGlobalCheckPercentage(Range):
    """
    Percentage of active Blocksanity and World 6-2 Bonus Area block checks that
    serve as global multiworld locations (containing items for other players).

    The remaining percentage is restricted to local filler items and traps for the NSMBDS player.
    0% = All block checks are local filler and traps.
    Hosts may cap the effective percentage (30% by default) without rejecting the seed.
    The host setting 'allow_unsafe_nsmbds_options: true' disables that cap.
    100% = All block checks are global multiworld locations.
    """
    display_name = "Blocksanity Global Check Percentage"
    range_start = 0
    range_end   = 100
    default     = 30


class WorldSixTwoBonusArea(Toggle):
    """
    Controls the 128 flying blocks in the World 6-2 bonus room.
    When enabled, these checks are included in the block check pool.

    Safety & Balance:
    - Never contains progression items.
    - Capped at a strict maximum of 16 global multiworld checks for other players;
      all remaining 112+ blocks in the room are reserved for local filler and traps.
    """
    display_name = "World 6-2 Bonus Area"
    default = 0


class SecretExitChecks(Toggle):
    """Include the 18 Secret Exit locations across the world map in the check pool."""
    display_name = "Secret Exit Checks"
    default = 0


class ToadHouseChecks(Toggle):
    """Include Toad House locations on the world map as check locations."""
    display_name = "Toad House Checks"
    default = 1


class SecretExitShortcutLogic(Toggle):
    """Allow secret-exit paths as shortcuts in world logic."""
    display_name = "Secret Exit Shortcut Logic"
    default = 0


class SecretExitWorldUnlockLogic(Toggle):
    """Allow the Mini-Mario castle exits to Worlds 4 and 7 in world logic."""
    display_name = "Secret Exit World Unlock Logic"
    default = 0


class CannonRouteLogic(Toggle):
    """Allow Warp Cannon routes to other worlds in world logic."""
    display_name = "Cannon Route Logic"
    default = 0


class AdvancedLocationItemPlacement(Choice):
    """
    Controls whether hard-to-reach or well-hidden locations (such as hidden
    blocks) can contain required progression items.

    allow_progression: Hard and hidden locations are treated normally and can
                       hold required items. (Default)
    non_progression:  Keeps required items out of hard or obscure checks.
    """
    display_name = "Advanced Location Item Placement"
    option_allow_progression = 0
    option_non_progression = 1
    default = 0


# =============================================================================
# 2. OVERWORLD & PROGRESSION LOGIC OPTIONS
# =============================================================================

class LevelRandomization(Choice):
    """
    off:           Keep every course in its vanilla slot. (Default)
    global:        Shuffle levels across all eight worlds.
    within_world:  Shuffle levels in the same world.

    Secret-exit levels, Towers, Castles, and normal levels are separate pools.
    World 8-Bowser's Castle always remains fixed.

    """
    display_name = "Level Randomization"
    option_off = 0
    option_global = 1
    option_within_world = 2
    default = 0


class StarCoinGateMode(Choice):
    """
    Controls Star-Coin signs on the overworld map.

    Every mode uses Star Coin tiers, including no_keys. Higher tiers require
    more total received Star Coins. Opening a sign costs Star Coin Gate Gap.

    no_keys:     Collect enough Star Coins for the sign's tier, without Gate Passes. (Default)
    progressive: Collect Star Coins and Progressive Gate Passes to unlock the
                 tiers one after another.
    individual:  Collect Star Coins and the matching named Gate Pass for each sign.
    Tower & Castle Keys are controlled separately.
    """
    display_name = "Star Coin Gate Mode"
    option_no_keys = 0
    alias_vanilla = 0
    option_progressive = 1
    option_individual = 2
    default = 0


class StarCoinGateGap(Range):
    """
    Star Coins between each logical overworld sign tier (3 through 5).
    Tier n requires n times this many total received Star Coins. Opening a
    sign also costs this many available Star Coins. Applies to the existing
    signs, including those leading to side levels, in every gate mode.
    """
    display_name = "Star Coin Gate Gap"
    range_start = 3
    range_end = 5
    default = 5

    @classmethod
    def from_slot_data(cls, value: object) -> "StarCoinGateGap":
        """Preserve prices of existing seeds, including former gaps one and two."""
        from .data.star_coin_gates import star_coin_gate_gap

        gap = star_coin_gate_gap({"star_coin_gate_gap": value})
        option = cls(cls.default)
        option.value = gap
        return option


class StarCoinTracking(Choice):
    """
    Controls when collected Star Coins become Archipelago location checks.

    after_level_completion: Use the vanilla behavior. Star Coins are only saved
                            after successfully finishing the level.
    instant:                Track Star Coins immediately when they are collected,
                            even if the level is exited or Mario dies. (Default)
    """
    display_name = "Star Coin Tracking"
    option_after_level_completion = 0
    option_instant = 1
    default = 1


class TowerCastleKeys(Toggle):
    """
    Include one physical key for every Tower and Castle in the item pool.
    When enabled, players must find each matching key to unlock its path gate.
    """
    display_name = "Tower & Castle Keys"
    default = 1


class FastStart(Toggle):
    """Start with the Grassland Tower Key when Tower & Castle Keys are enabled.

    This opens World 1-Tower instantly and gives you more checks at the start.
    """
    display_name = "Fast Start"


class LicenseMiniMushroom(Toggle):
    """
    Include Mini Mushroom Permit in the item pool and logic.
    Needed for Secret Exits.
    """
    display_name = "License: Mini Mushroom"
    default = 1


class LicenseBlueShell(Toggle):
    """
    Include Blue Shell Permit in the item pool and logic.
    Needed for Secret Exits.
    """
    display_name = "License: Blue Shell"
    default = 1


class LicenseMegaMushroom(Toggle):
    """Include Mega Mushroom Permit in the item pool and logic."""
    display_name = "License: Mega Mushroom"
    default = 1


class LicenseMushroom(Toggle):
    """Include Super Mushroom Permit in the item pool and logic."""
    display_name = "License: Super Mushroom"
    default = 0


class LicenseFireFlower(Toggle):
    """Include Fire Flower Permit in the item pool and logic."""
    display_name = "License: Fire Flower"
    default = 1


class LicenseTouchscreenPocket(Toggle):
    """Include Touchscreen Pocket Permit (reserve item storage) in the item pool and logic.
       If enabled, players cannot use the Touchscreen Pocket until they find the Permit item in the multiworld."""
    display_name = "License: Touchscreen Pocket"
    default = 0


class PowerupPermitPlacement(Choice):
    """Controls placement of the permits chosen in Selected Powerup Permits.

    normal: No additional placement restrictions. (Default)
    early: Selected permits are guaranteed to be logically reachable by check sphere 2.
    """
    display_name = "Powerup Permit Placement"
    option_normal = 0
    option_early = 1
    default = 0


class SelectedPowerupPermits(OptionSet):
    """Permits placed early when Powerup Permit Placement is early.

    Use Permit item names, not consumable Powerups. An empty list applies no
    placement restrictions; normal placement ignores this selection.
    Defaults to Mushroom, Fire Flower, and Touchscreen Pocket Permits.
    Permits with disabled licenses are ignored.
    """
    display_name = "Selected Powerup Permits"
    valid_keys = frozenset((*POWERUP_ITEM_LICENSES.values(), TOUCHSCREEN_RESERVE_LICENSE))
    default = frozenset({MUSHROOM_LICENSE, FIRE_FLOWER_LICENSE, TOUCHSCREEN_RESERVE_LICENSE})


# =============================================================================
# 3. FILLER ITEM OPTIONS
# =============================================================================

FILLER_ITEMS_BY_KEY: dict[str, tuple[str, ...]] = {
    "powerups": ("Mushroom", "Fire Flower", "Blue Shell", "Mini Mushroom", "Mega Mushroom"),
    "starman": ("Starman Buff",),
    "extra_lives": ("1-Up Mushroom", "3-Up Moon"),
    "coins": ("Small Coin Bundle", "Coin Bundle", "Large Coin Bundle"),
    "time_capsule": ("Time Capsule",),
    "starman_lite": ("Starman Lite",),
    "trap_shield": ("Trap Shield",),
    "care_package": ("Small Care Package",),
    "life_insurance": ("Life Insurance",),
}


class FillerItems(OptionSet):
    """
    Filler item categories enabled for the item pool. Remove an entry to disable
    that category. If all categories are disabled, ordinary filler slots contain Nothing.

    powerups:      Mushrooms, Fire Flowers, Blue Shells, Mini Mushrooms, and Mega Mushrooms.
    starman:       15 seconds of invincibility.
    extra_lives:   1-Up Mushrooms and rare 3-Up Moons.
    coins:         Bundles of 10, 25, or 50 Coins.
    time_capsule:  Adds 30 seconds to the current level timer.
    starman_lite:  Five seconds of invincibility.
    trap_shield:   Blocks the next received trap.
    care_package:  Grants time, Coins, and one life.
    life_insurance: Prevents the next death from consuming a life.
    """
    display_name = "Filler Items"
    valid_keys = frozenset(FILLER_ITEMS_BY_KEY)
    default = valid_keys


# =============================================================================
# 4. TRAP & DEATH LINK OPTIONS
# =============================================================================

class TrapPercentage(Range):
    """
    Percentage of filler item slots that will be replaced with traps.
    Set to 0 to disable all traps.

    Hosts may cap the effective percentage (50% by default) without rejecting the seed.
    The host setting 'allow_unsafe_nsmbds_options: true' disables that cap.
    """
    display_name = "Trap Percentage"
    range_start = 0
    range_end   = 100
    default     = 15


class BonkTrapCanKill(Toggle):
    """
    If enabled, receiving a Bonk / Damage Trap while already Small Mario (no power-up)
    will killing Mario and triggering Death Link if enabled.
    If disabled (default), receiving a Bonk / Damage Trap as Small Mario will be non-lethal.
    """
    display_name = "Bonk Trap Can Kill"
    default = 0


class DeathLinkTriggersOnInsuredDeath(Toggle):
    """
    Whether dying locally while holding a Life Insurance charge should trigger a Death Link to other players.
    If true, insured local deaths send a Death Link.
    If false (default), insured local deaths do not send a Death Link to other players.
    """
    display_name = "Death Link: Trigger on Insured Deaths"
    default = 0


class DeathLinkGracePercentage(Range):
    """
    Percentage chance that an incoming Death Link is ignored completely.
    A value of 0 applies every incoming Death Link. The maximum of 75 still
    allows one quarter of incoming Death Links through on average.
    Local eligible deaths are always sent while Death Link is enabled.
    """
    display_name = "Death Link: Grace Percentage"
    range_start = 0
    range_end = 75
    default = 0


class DeathLinkAmnesty(Range):
    """
    Number of eligible local deaths required to send one Death Link.
    Set to 1 to send every eligible death, or 5 to send only every fifth.
    Deaths caused by incoming Death Links and Return to Map do not count.
    """
    display_name = "Death Link: Amnesty"
    range_start = 1
    range_end = 30
    default = 1


class DeathLinkCooldownSeconds(Range):
    """
    Number of seconds after an incoming Death Link effect is applied during which
    further incoming Death Links are ignored. The cooldown starts only after the
    queued effect is successfully applied in a level.
    """
    display_name = "Death Link: Cooldown Seconds"
    range_start = 0
    range_end = 300
    default = 0


class DeathLinkEffect(Choice):
    """
    Effect used for incoming Death Links.

    death:          Defeat Mario by expiring the level timer.
    damage:         Apply a normal hit; powered-up Mario loses a power-up and Small Mario dies.
    timer_drain:    Remove 100 seconds from the level timer, possibly reducing it to zero.
    lose_all_coins: Set the current normal Coin counter to zero.
    random_effect:  Choose one of the four effects independently for every accepted Death Link.
    """
    display_name = "Death Link: Effect"
    option_death = 0
    option_damage = 1
    option_timer_drain = 2
    option_lose_all_coins = 3
    option_random_effect = 4
    default = 0


class DeathLinkRandomEffects(OptionSet):
    """
    Effects that may be selected when Death Link: Effect is set to random_effect.
    If empty while random_effect is selected, generation restores the documented
    default pool deterministically.
    """
    display_name = "Death Link: Random Effects"
    valid_keys = frozenset({"death", "damage", "timer_drain", "lose_all_coins"})
    default = valid_keys


TRAP_ITEMS_BY_KEY: dict[str, str] = {
    "hyper_speed": "Super Speed",
    "slow_speed": "Slowness",
    "walljump_lock": "Slippery Gloves",
    "no_jump": "Ground Bound",
    "reverse_controls": "Hyper Confusion",
    "no_sprint": "No Sprint",
    "button_roulette": "Button Swap",
    "ice_shoes": "Ice Shoes",
    "heavy_mario": "Heavy Mario",
    "auto_run": "Can't Stop",
    "sticky_buttons": "Sticky Buttons",
    "coin_tax": "Coin Tax",
    "camera_drift": "Camera Drift",
    "screen_flip": "Screen Flip",
    "camera_sway": "Drunk Camera",
    "boo_curse": "Boo Curse",
    "im_stuck": "I'm Stuck",
    "screen_tint": "Screen Tint",
    "retro_filter": "Retro Filter",
    "spotlight": "Spotlight",
    "ground_clap": "Ground Clap",
    "head_bonk": "Head Bonk",
    "crazy_pixels": "Pixelation",
    "bonk": "Bonk Trap",
    "timer_drain": "Time Drain",
    "coin_thief": "Coin Thief",
    "no_turnaround": "No Turnaround Trap",
    "powerup_pickpocket": "Power-Up Pickpocket Trap",
}


class Traps(OptionSet):
    """
    Trap types enabled for the item pool. Remove an entry to disable that trap.
    An empty list disables all traps, regardless of Trap Percentage.

    hyper_speed:         Makes Mario run much faster.
    slow_speed:          Makes Mario move more slowly.
    walljump_lock:       Temporarily disables wall jumps.
    no_jump:             Temporarily prevents jumping.
    reverse_controls:    Reverses left and right.
    no_sprint:           Temporarily disables sprinting.
    button_roulette:     Swaps the jump and sprint buttons.
    ice_shoes:           Makes stopping and turning slippery.
    heavy_mario:         Lowers jumps and makes Mario fall faster.
    auto_run:            Forces Mario to keep running.
    sticky_buttons:      Briefly keeps released directions held.
    coin_tax:            Removes up to ten Coins.
    camera_drift:        Pulls the camera to one side.
    screen_flip:         Turns both DS screens upside down.
    camera_sway:         Makes the camera sway left and right.
    boo_curse:           Repeatedly reverses horizontal controls.
    im_stuck:            Holds Mario in place for three seconds.
    screen_tint:         Covers the game with a colored tint.
    retro_filter:        Adds an old-screen color and scanline effect.
    spotlight:           Darkens everything outside a small visible area.
    ground_clap:         Ground pounds damage Mario temporarily.
    head_bonk:           Hitting a block from below damages Mario temporarily.
    crazy_pixels:        Makes the game view appear pixelated.
    bonk:                Immediately damages Mario.
    timer_drain:         Removes 50 seconds from the level timer.
    coin_thief:          Removes all normal Coins.
    no_turnaround:       Temporarily locks movement to the first chosen direction.
    powerup_pickpocket:  Steals the touchscreen reserve Power-Up.
    """
    display_name = "Traps"
    valid_keys = frozenset(TRAP_ITEMS_BY_KEY)
    default = valid_keys


# =============================================================================
# 5. COSMETIC & CHARACTER CUSTOMIZATION
# =============================================================================

class PlayerPalette(Choice):
    """
    Choose a per-seed color palette for a level character model.

    vanilla:        Original character colors. (Default)
    crimson:        Vibrant red palette.
    emerald:        Rich green palette.
    sapphire:       Deep blue palette.
    purple:         Royal purple palette.
    monochrome:     Black & white grayscale palette.
    random_preset:  Single prepared palette per seed.
    crazy_random:   Wild random palette.
    pastel_rosa:    Soft pastel pink palette.
    gold:           Shining golden palette.
    silver:         Sleek silver palette.
    peach:          Princess Peach color palette.
    """

    option_vanilla = 0
    option_crimson = 1
    option_emerald = 2
    option_sapphire = 3
    option_purple = 4
    option_monochrome = 5
    option_random_preset = 6
    option_crazy_random = 7
    option_pastel_rosa = 8
    option_gold = 9
    option_silver = 10
    option_peach = 11
    default = 0


class MarioPalette(PlayerPalette):
    """Color palette used by Mario's in-level body and head models."""
    display_name = "Mario Palette"


class LuigiPalette(PlayerPalette):
    """Color palette used by Luigi's in-level body and head models."""
    display_name = "Luigi Palette"


class SecondaryScreenBackground(Choice):
    """
    Choose whether the in-level lower-screen backgrounds retain their normal
    assignments, are shuffled, or use one specific background in every level.

    vanilla:           Keep the original secondary-screen backgrounds. (Default)
    randomized:        Shuffle all five backgrounds so every assignment changes.
    white_bricks:      Use the white brick background everywhere.
    star_pattern:      Use the yellow star pattern everywhere.
    blue_bricks:       Use the dark blue brick background everywhere.
    mario_silhouette:  Use the red Mario silhouette everywhere.
    classic_overworld: Use the classic overworld scene everywhere.
    """
    display_name = "Secondary Screen Background"
    option_vanilla = 0
    option_randomized = 1
    option_white_bricks = 2
    option_star_pattern = 3
    option_blue_bricks = 4
    option_mario_silhouette = 5
    option_classic_overworld = 6
    default = 0


class MusicRandomization(Choice):
    """
    Randomize complete music sequences while keeping boss music, temporary
    power-up music, jingles, ambience, menus, and minigames untouched.
    Level music keeps each area's original timing for enemy BAH cues.

    off:                     Keep all music vanilla. (Default)
    level:                   Shuffle the 11 normal level themes among levels.
    level_and_worlds:        Also shuffle the eight world-map themes.
    mixed_level_and_worlds:  Mix all 19 level and world-map themes across both
                             the story levels and the eight world maps.
    """
    display_name = "Music Randomization"
    option_off = 0
    option_level = 1
    option_level_and_worlds = 2
    option_mixed_level_and_worlds = 3
    default = 0


# =============================================================================
# 6. NSMBDS OPTIONS DATACLASS
# =============================================================================

@dataclass
class NSMBDSOptions(PerGameCommonOptions):
    # Goal
    goal:                                 Goal
    required_star_coins:                  RequiredStarCoins
    # Minigames
    minigames:                           Minigames
    minigame_passes:                     MinigamePasses
    minigame_selection:                  MinigameSelection
    minigame_checks:                     MinigameChecks
    minigame_difficulty:                 MinigameDifficulty
    minigame_difficulty_pool:            MinigameDifficultyPool
    minigame_collection_length:          MinigameCollectionLength
    minigame_difficulty_overrides:       MinigameDifficultyOverrides
    minigame_item_placement:              MinigameItemPlacement
    # Story Location Checks
    red_coin_checks:                      RedCoinChecks
    one_up_block_checks:                  OneUpBlockChecks
    one_up_block_item_placement:         OneUpBlockItemPlacement
    blocksanity:                          Blocksanity
    blocksanity_item_placement:           BlocksanityItemPlacement
    blocksanity_global_check_percentage:  BlocksanityGlobalCheckPercentage
    world_6_2_bonus_area:                 WorldSixTwoBonusArea
    secret_exit_checks:                   SecretExitChecks
    toad_house_checks:                    ToadHouseChecks
    secret_exit_shortcut_logic:           SecretExitShortcutLogic
    secret_exit_world_unlock_logic:       SecretExitWorldUnlockLogic
    cannon_route_logic:                    CannonRouteLogic
    advanced_location_item_placement:     AdvancedLocationItemPlacement

    # Overworld & Progression Logic
    level_randomization:                  LevelRandomization
    star_coin_gate_mode:                  StarCoinGateMode
    star_coin_gate_gap:                   StarCoinGateGap
    star_coin_tracking:                   StarCoinTracking
    tower_castle_keys:                    TowerCastleKeys
    fast_start:                           FastStart
    license_mini_mushroom:               LicenseMiniMushroom
    license_blue_shell:                  LicenseBlueShell
    license_mega_mushroom:               LicenseMegaMushroom
    license_mushroom:                    LicenseMushroom
    license_fire_flower:                 LicenseFireFlower
    license_touchscreen_pocket:          LicenseTouchscreenPocket
    powerup_permit_placement:             PowerupPermitPlacement
    selected_powerup_permits:             SelectedPowerupPermits

    # Filler & Trap Pools
    filler_items:                         FillerItems
    traps:                                Traps

    # Traps & Death Link
    trap_percentage:                      TrapPercentage
    bonk_trap_can_kill:                   BonkTrapCanKill
    death_link:                           DeathLink
    death_link_amnesty:                   DeathLinkAmnesty
    death_link_grace_percentage:          DeathLinkGracePercentage
    death_link_cooldown_seconds:           DeathLinkCooldownSeconds
    death_link_effect:                    DeathLinkEffect
    death_link_random_effects:            DeathLinkRandomEffects
    death_link_triggers_on_insured_death: DeathLinkTriggersOnInsuredDeath

    # Character Palettes
    mario_palette:                        MarioPalette
    luigi_palette:                        LuigiPalette
    secondary_screen_background:          SecondaryScreenBackground
    music_randomization:                   MusicRandomization


NSMBDS_OPTION_GROUPS = [
    OptionGroup("Goal Settings", [
        Goal,
        RequiredStarCoins,
    ]),
    OptionGroup("Location Checks", [
        RedCoinChecks,
        OneUpBlockChecks,
        OneUpBlockItemPlacement,
        Blocksanity,
        BlocksanityItemPlacement,
        BlocksanityGlobalCheckPercentage,
        WorldSixTwoBonusArea,
        SecretExitChecks,
        ToadHouseChecks,
        AdvancedLocationItemPlacement,
    ]),
    OptionGroup("Overworld & Progression", [
        LevelRandomization,
        StarCoinGateMode,
        StarCoinGateGap,
        StarCoinTracking,
        TowerCastleKeys,
        FastStart,
        SecretExitShortcutLogic,
        SecretExitWorldUnlockLogic,
        CannonRouteLogic,
        LicenseMiniMushroom,
        LicenseBlueShell,
        LicenseMegaMushroom,
        LicenseMushroom,
        LicenseFireFlower,
        LicenseTouchscreenPocket,
        PowerupPermitPlacement,
        SelectedPowerupPermits,
    ]),
    OptionGroup("Filler Items", [
        FillerItems,
    ]),
    OptionGroup("Traps", [
        TrapPercentage,
        Traps,
        BonkTrapCanKill,
    ]),
    OptionGroup("Death Link", [
        DeathLink,
        DeathLinkAmnesty,
        DeathLinkGracePercentage,
        DeathLinkCooldownSeconds,
        DeathLinkEffect,
        DeathLinkRandomEffects,
        DeathLinkTriggersOnInsuredDeath,
    ]),
    OptionGroup("Minigames", [
        Minigames, MinigamePasses, MinigameSelection, MinigameChecks, MinigameDifficulty,
        MinigameDifficultyPool, MinigameCollectionLength,
        MinigameDifficultyOverrides, MinigameItemPlacement]),
    OptionGroup("Cosmetics", [
        MarioPalette,
        LuigiPalette,
        SecondaryScreenBackground,
        MusicRandomization,
    ]),
]
