import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime, timedelta
import random
import json
import os
import re
import uuid
from typing import Optional, Tuple, Dict, List
from enum import Enum
from dataclasses import dataclass
from statistics import mean, median, stdev

# Seed data — only used to populate state["teams"] the very first time the bot
# runs (no vbl_state.json on disk yet). After that, /vbl addteam and
# /vbl removeteam are the source of truth and this dict is never read again.
SEED_TEAMS = {
    "1513193315854717090": {"name": "Detroit Pistons", "emoji_name": "579021pistons", "conference": "EAST"},
    "1515530946617806909": {"name": "Atlanta Hawks", "emoji_name": "hawks", "conference": "EAST"},
    "1515513342179934288": {"name": "Boston Celtics", "emoji_name": "celtics", "conference": "EAST"},
    "1515736812570542314": {"name": "Orlando Magic", "emoji_name": "3090magic", "conference": "EAST"},
    "1513358001346576444": {"name": "Philadelphia 76ers", "emoji_name": "76ers", "conference": "EAST"},
    "1506787095535026376": {"name": "Indiana Pacers", "emoji_name": "9445pacers", "conference": "EAST"},
    "1508158935046291478": {"name": "New York Knicks", "emoji_name": "8941knicks", "conference": "EAST"},
    "1514062534469095524": {"name": "Memphis Grizzlies", "emoji_name": "4737grizzlies", "conference": "WEST"},
    "1506784850470764674": {"name": "Chicago Bulls", "emoji_name": "959909bulls", "conference": "WEST"},
    "1515569737508061204": {"name": "Miami Heat", "emoji_name": "5463heat", "conference": "EAST"},
    "1506784403538317452": {"name": "Denver Nuggets", "emoji_name": "7985nuggets", "conference": "WEST"},
    "1513360343018246274": {"name": "Houston Rockets", "emoji_name": "4635rockets", "conference": "WEST"},
    "1516213852013068369": {"name": "Portland Trail Blazers", "emoji_name": "8613trailblazers", "conference": "WEST"},
    "1508157565559771248": {"name": "Golden State Warriors", "emoji_name": "7061warriors", "conference": "WEST"},
    "1506784605037002803": {"name": "San Antonio Spurs", "emoji_name": "1274spurs", "conference": "WEST"},
    "1518073332552044845": {"name": "Utah Jazz", "emoji_name": "1672jazz", "conference": "WEST"},
    "1506784220968910958": {"name": "Oklahoma City Thunder", "emoji_name": "149222thunder", "conference": "WEST"},
    "1515512329415037128": {"name": "Cleveland Cavaliers", "emoji_name": "cavaliers", "conference": "EAST"},
    "1506786320100622356": {"name": "Brooklyn Nets", "emoji_name": "605176nets", "conference": "EAST"},
    "1506796042107097239": {"name": "Dallas Mavericks", "emoji_name": "6534mavericks", "conference": "WEST"},
}

FRANCHISE_OWNER_ROLE_ID = 1506787327060738098
SCHEDULE_CHANNEL_ID = 1518346706352209991
PING_CHANNEL_ID = 1518530970834174103
STANDINGS_CHANNEL_ID = 1518343885099630612
RESULTS_CHANNEL_ID = 1518343956860109113

EMBED_COLOR_EAST = 0xC9082A
EMBED_COLOR_WEST = 0x1D428A
EMBED_COLOR_CROSS = 0x9B59B6
EMBED_COLOR_STANDINGS = 0xF1C40F
EMBED_COLOR_SUCCESS = 0x2ECC71
EMBED_COLOR_ERROR = 0xE74C3C
EMBED_COLOR_INFO = 0x3498DB
EMBED_COLOR_PLAYOFF = 0xFFD700
EMBED_COLOR_INJURY = 0xFF6B6B

STATE_FILE = os.path.join(os.path.dirname(__file__), "vbl_state.json")

# Award types
class AwardType(Enum):
    MVP = "MVP"
    DPOY = "Defensive Player of the Year"
    MIP = "Most Improved Player"
    ROTY = "Rookie of the Year"

# Playoff types
class PlayoffFormat(Enum):
    SINGLE_ELIM = "Single Elimination"
    BEST_OF_3 = "Best of 3"
    BEST_OF_5 = "Best of 5"
    BEST_OF_7 = "Best of 7"


def default_record() -> dict:
    return {
        "wins": 0,
        "losses": 0,
        "points_for": 0,
        "points_against": 0,
        "head_to_head": {},
        "streaks": {"current": 0, "max_win": 0, "max_loss": 0},
        "home_away": {"home_wins": 0, "home_losses": 0, "away_wins": 0, "away_losses": 0},
    }


def default_team_data() -> dict:
    return {
        "injuries": [],
        "trades": [],
        "awards": [],
        "playoff_seed": None,
        "playoff_stats": {},
    }


def load_state() -> dict:
    if not os.path.exists(STATE_FILE):
        teams = {team_id: dict(info) for team_id, info in SEED_TEAMS.items()}
        return {
            "current_week": 0,
            "schedule_history": [],
            "teams": teams,
            "standings": {team_id: default_record() for team_id in teams},
            "team_data": {team_id: default_team_data() for team_id in teams},
            "standings_message_id": None,
            "results_message_ids": {},
            "playoffs_enabled": False,
            "playoffs_bracket": {},
            "season_stats": {},
            "result_history": [],
        }
    with open(STATE_FILE, "r") as f:
        state = json.load(f)

    if "teams" not in state:
        state["teams"] = {team_id: dict(info) for team_id, info in SEED_TEAMS.items()}

    if "standings" not in state:
        state["standings"] = {team_id: default_record() for team_id in state["teams"]}
    
    for team_id in state["teams"]:
        state["standings"].setdefault(team_id, default_record())
        state["standings"][team_id].setdefault("head_to_head", {})
        state["standings"][team_id].setdefault("streaks", {"current": 0, "max_win": 0, "max_loss": 0})
        state["standings"][team_id].setdefault("home_away", {"home_wins": 0, "home_losses": 0, "away_wins": 0, "away_losses": 0})
    
    state.setdefault("team_data", {team_id: default_team_data() for team_id in state["teams"]})
    for team_id in state["teams"]:
        state["team_data"].setdefault(team_id, default_team_data())
    
    state.setdefault("standings_message_id", None)
    state.setdefault("schedule_history", [])
    state.setdefault("results_message_ids", {})
    state.setdefault("playoffs_enabled", False)
    state.setdefault("playoffs_bracket", {})
    state.setdefault("season_stats", {})
    state.setdefault("result_history", [])

    for week_entry in state["schedule_history"]:
        week_entry.setdefault("results", [])

    return state


def save_state(state: dict) -> None:
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def team_name(state: dict, team_id: str) -> str:
    team = state["teams"].get(team_id)
    return team["name"] if team else f"Unknown Team ({team_id})"


def team_conference(state: dict, team_id: str) -> str | None:
    team = state["teams"].get(team_id)
    return team["conference"] if team else None


def conference_pool(state: dict, conference: str) -> set[str]:
    return {tid for tid, info in state["teams"].items() if info.get("conference") == conference}


def matchup_conference_tag(state: dict, team_a: str, team_b: str) -> str:
    conf_a = team_conference(state, team_a)
    conf_b = team_conference(state, team_b)
    if conf_a == "EAST" and conf_b == "EAST":
        return "EAST"
    if conf_a == "WEST" and conf_b == "WEST":
        return "WEST"
    if conf_a == conf_b and conf_a is not None:
        return conf_a
    return "EAST vs WEST" if {conf_a, conf_b} & {"EAST", "WEST"} else "CROSS"


def get_team_emoji(guild: discord.Guild, state: dict, team_id: str) -> str:
    team = state["teams"].get(team_id)
    emoji_name = team.get("emoji_name") if team else None
    if not emoji_name:
        return "⚪"
    for emoji in guild.emojis:
        if emoji.name == emoji_name:
            return str(emoji)
    return "⚪"


def slugify_team_id(name: str) -> str:
    """Generates a stable, readable team_id from a team name, e.g. 'Las Vegas Aces' -> 'las-vegas-aces'."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or uuid.uuid4().hex[:12]


LEGACY_ABBREVIATIONS = {
    "det": "1513193315854717090", "pistons": "1513193315854717090",
    "atl": "1515530946617806909", "hawks": "1515530946617806909",
    "bos": "1515513342179934288", "celtics": "1515513342179934288", "celts": "1515513342179934288",
    "orl": "1515736812570542314", "magic": "1515736812570542314",
    "phi": "1513358001346576444", "sixers": "1513358001346576444", "76ers": "1513358001346576444",
    "ind": "1506787095535026376", "pacers": "1506787095535026376",
    "nyk": "1508158935046291478", "knicks": "1508158935046291478",
    "mem": "1514062534469095524", "grizzlies": "1514062534469095524", "grizz": "1514062534469095524",
    "chi": "1506784850470764674", "bulls": "1506784850470764674",
    "mia": "1515569737508061204", "heat": "1515569737508061204",
    "den": "1506784403538317452", "nuggets": "1506784403538317452", "nugs": "1506784403538317452",
    "hou": "1513360343018246274", "rockets": "1513360343018246274",
    "por": "1516213852013068369", "blazers": "1516213852013068369", "trailblazers": "1516213852013068369",
    "gsw": "1508157565559771248", "warriors": "1508157565559771248", "dubs": "1508157565559771248",
    "sas": "1506784605037002803", "spurs": "1506784605037002803",
    "utah": "1518073332552044845", "jazz": "1518073332552044845",
    "okc": "1506784220968910958", "thunder": "1506784220968910958",
    "cle": "1515512329415037128", "cavs": "1515512329415037128", "cavaliers": "1515512329415037128",
    "bkn": "1506786320100622356", "nets": "1506786320100622356",
    "dal": "1506796042107097239", "mavs": "1506796042107097239", "mavericks": "1506796042107097239",
}


def find_team_id_by_name(state: dict, name: str) -> str | None:
    normalized = name.strip().lower()
    teams = state["teams"]

    legacy_id = LEGACY_ABBREVIATIONS.get(normalized)
    if legacy_id and legacy_id in teams:
        return legacy_id

    for team_id, info in teams.items():
        if info["name"].lower() == normalized:
            return team_id
    for team_id, info in teams.items():
        if normalized in team_id.lower():
            return team_id
    for team_id, info in teams.items():
        if normalized in info["name"].lower():
            return team_id
    return None


def generate_matchups(team_ids: list[str]) -> list[tuple[str, str]]:
    pool = team_ids.copy()
    random.shuffle(pool)
    return [(pool[i], pool[i + 1]) for i in range(0, len(pool) - 1, 2)]


def win_pct(record: dict) -> float:
    games = record["wins"] + record["losses"]
    if games == 0:
        return 0.0
    return record["wins"] / games


def parse_score(score: str) -> tuple[int, int] | None:
    """Parses 'winner-loser' style scores like '102-98' into (higher, lower) ints. Returns None if unparseable."""
    cleaned = score.strip().replace(" ", "")
    for sep in ("-", ":", "/"):
        if sep in cleaned:
            parts = cleaned.split(sep)
            if len(parts) == 2:
                try:
                    a, b = int(parts[0]), int(parts[1])
                    return max(a, b), min(a, b)
                except ValueError:
                    continue
    return None


def update_streak(record: dict, is_win: bool) -> None:
    """Updates win/loss streaks."""
    if is_win:
        if record["streaks"]["current"] >= 0:
            record["streaks"]["current"] += 1
        else:
            record["streaks"]["current"] = 1
        record["streaks"]["max_win"] = max(record["streaks"]["max_win"], record["streaks"]["current"])
    else:
        if record["streaks"]["current"] <= 0:
            record["streaks"]["current"] -= 1
        else:
            record["streaks"]["current"] = -1
        record["streaks"]["max_loss"] = max(record["streaks"]["max_loss"], abs(record["streaks"]["current"]))


def record_result(
    state: dict,
    winner_id: str,
    loser_id: str,
    winner_points: int = None,
    loser_points: int = None,
    is_home: bool = True,
) -> None:
    """Records a game result with advanced stats."""
    standings = state["standings"]
    standings[winner_id]["wins"] += 1
    standings[loser_id]["losses"] += 1

    # Update streaks
    update_streak(standings[winner_id], True)
    update_streak(standings[loser_id], False)

    # Update home/away records
    if is_home:
        standings[winner_id]["home_away"]["home_wins"] += 1
        standings[loser_id]["home_away"]["away_losses"] += 1
    else:
        standings[winner_id]["home_away"]["away_wins"] += 1
        standings[loser_id]["home_away"]["home_losses"] += 1

    if winner_points is not None and loser_points is not None:
        standings[winner_id]["points_for"] += winner_points
        standings[winner_id]["points_against"] += loser_points
        standings[loser_id]["points_for"] += loser_points
        standings[loser_id]["points_against"] += winner_points

    h2h_w = standings[winner_id]["head_to_head"]
    h2h_l = standings[loser_id]["head_to_head"]
    h2h_w[loser_id] = h2h_w.get(loser_id, 0) + 1
    h2h_l[winner_id] = h2h_l.get(winner_id, 0) - 1

    # Add to result history
    state["result_history"].append({
        "week": state["current_week"],
        "timestamp": datetime.utcnow().isoformat(),
        "winner": winner_id,
        "loser": loser_id,
        "winner_points": winner_points,
        "loser_points": loser_points,
    })


def undo_result(state: dict, result_entry: dict) -> bool:
    """Removes a recorded result and updates standings."""
    winner_id = result_entry["winner"]
    loser_id = result_entry["loser"]
    winner_points = result_entry.get("winner_points")
    loser_points = result_entry.get("loser_points")

    standings = state["standings"]
    if standings[winner_id]["wins"] == 0 or standings[loser_id]["losses"] == 0:
        return False

    standings[winner_id]["wins"] -= 1
    standings[loser_id]["losses"] -= 1

    if winner_points is not None and loser_points is not None:
        standings[winner_id]["points_for"] -= winner_points
        standings[winner_id]["points_against"] -= loser_points
        standings[loser_id]["points_for"] -= loser_points
        standings[loser_id]["points_against"] -= winner_points

    h2h_w = standings[winner_id]["head_to_head"]
    h2h_l = standings[loser_id]["head_to_head"]
    h2h_w[loser_id] = max(0, h2h_w.get(loser_id, 0) - 1)
    h2h_l[winner_id] = max(0, h2h_l.get(winner_id, 0) + 1)

    return True


def reset_standings(state: dict) -> None:
    state["standings"] = {team_id: default_record() for team_id in state["teams"]}
    for week_entry in state["schedule_history"]:
        week_entry["results"] = []
    state["standings_message_id"] = None
    state["results_message_ids"] = {}


def sort_key(team_id: str, state: dict):
    record = state["standings"][team_id]
    return (-win_pct(record), record["losses"], team_name(state, team_id))


def head_to_head_record(team_a: str, team_b: str, state: dict) -> tuple[int, int]:
    """Returns (team_a_wins, team_b_wins) in the season series between the two."""
    a_wins_vs_b = max(state["standings"][team_a]["head_to_head"].get(team_b, 0), 0)
    b_wins_vs_a = max(state["standings"][team_b]["head_to_head"].get(team_a, 0), 0)
    return a_wins_vs_b, b_wins_vs_a


def break_tie(team_a: str, team_b: str, state: dict) -> int:
    """
    NBA tiebreak ladder, two-team version:
    1. Head-to-head season series (decided series wins it)
    2. Fewest losses
    3. Alphabetical (stable fallback)
    Returns -1 if team_a ranks above team_b, 1 if below, 0 if still tied.
    """
    a_wins, b_wins = head_to_head_record(team_a, team_b, state)
    if a_wins != b_wins:
        return -1 if a_wins > b_wins else 1

    a_losses = state["standings"][team_a]["losses"]
    b_losses = state["standings"][team_b]["losses"]
    if a_losses != b_losses:
        return -1 if a_losses < b_losses else 1

    return -1 if team_name(state, team_a) < team_name(state, team_b) else 1


def ranked_team_ids(state: dict, pool: set[str]) -> list[str]:
    teams = list(pool)
    teams.sort(key=lambda tid: sort_key(tid, state))

    final = []
    i = 0
    while i < len(teams):
        j = i + 1
        while j < len(teams) and sort_key(teams[j], state) == sort_key(teams[i], state):
            j += 1
        tied_group = teams[i:j]
        if len(tied_group) == 2:
            outcome = break_tie(tied_group[0], tied_group[1], state)
            if outcome > 0:
                tied_group = [tied_group[1], tied_group[0]]
        elif len(tied_group) > 2:
            tied_group.sort(key=lambda tid: (
                state["standings"][tid]["losses"],
                team_name(state, tid),
            ))
        final.extend(tied_group)
        i = j

    return final


def games_behind(leader_record: dict, team_record: dict) -> float:
    return ((leader_record["wins"] - team_record["wins"]) + (team_record["losses"] - leader_record["losses"])) / 2


def point_diff(record: dict) -> int:
    return record["points_for"] - record["points_against"]


def ppg(record: dict) -> float:
    """Points per game."""
    games = record["wins"] + record["losses"]
    return record["points_for"] / games if games > 0 else 0.0


def ppg_allowed(record: dict) -> float:
    """Points allowed per game."""
    games = record["wins"] + record["losses"]
    return record["points_against"] / games if games > 0 else 0.0


def build_week_results_embed(guild: discord.Guild, state: dict, week_entry: dict) -> discord.Embed:
    week = week_entry["week"]
    results = week_entry.get("results", [])

    embed = discord.Embed(
        title=f"🏀  Week {week} Results",
        color=EMBED_COLOR_STANDINGS,
    )

    if not results:
        embed.description = "_No results logged yet this week._"
        embed.timestamp = datetime.utcnow()
        return embed

    lines = []
    for game_number, res in enumerate(results, start=1):
        winner_id = res["winner"]
        loser_id = res["loser"]
        winner_emoji = get_team_emoji(guild, state, winner_id)
        loser_emoji = get_team_emoji(guild, state, loser_id)
        winner_pts = res.get("winner_points")
        loser_pts = res.get("loser_points")

        line = f"`{game_number:>2}`  {winner_emoji} **{team_name(state, winner_id)}**"
        if winner_pts is not None and loser_pts is not None:
            line += f"  `{winner_pts}-{loser_pts}`"
        line += f"  def.  **{team_name(state, loser_id)}** {loser_emoji}"
        lines.append(line)

    embed.description = "\n".join(lines)
    embed.set_footer(text=f"Virtual Basketball League  ·  {len(results)} game(s) played this week")
    embed.timestamp = datetime.utcnow()
    return embed


def build_standings_embed(guild: discord.Guild, state: dict) -> discord.Embed:
    embed = discord.Embed(
        title="📊  VBL Standings",
        color=EMBED_COLOR_STANDINGS,
    )

    pools = [("Eastern Conference", conference_pool(state, "EAST")), ("Western Conference", conference_pool(state, "WEST"))]
    unassigned = {tid for tid, info in state["teams"].items() if info.get("conference") not in ("EAST", "WEST")}
    if unassigned:
        pools.append(("Unassigned", unassigned))

    for label, pool in pools:
        if not pool:
            continue
        ranked = ranked_team_ids(state, pool)
        leader_record = state["standings"][ranked[0]] if ranked else None

        header = "`RK  W -  L  PCT    GB    PD  PPG`"
        lines = [header]
        for rank, team_id in enumerate(ranked, start=1):
            record = state["standings"][team_id]
            emoji = get_team_emoji(guild, state, team_id)
            name = team_name(state, team_id)
            pct = win_pct(record)
            gb = games_behind(leader_record, record) if leader_record else 0.0
            gb_str = "-" if gb == 0 else f"{gb:.1f}"
            pd = point_diff(record)
            pd_str = f"+{pd}" if pd > 0 else str(pd)
            ppg_val = ppg(record)
            lines.append(
                f"`{rank:>2}` {emoji} **{name}**\n"
                f"　　`{record['wins']:>2} - {record['losses']:<2}  .{int(pct*1000):03d}   {gb_str:>4}   {pd_str:>5}  {ppg_val:>5.1f}`"
            )
        embed.add_field(name=f"🏀  {label}", value="\n".join(lines), inline=False)

    total_games = sum(r["wins"] for r in state["standings"].values())
    embed.set_footer(text=f"Virtual Basketball League  ·  {total_games} games played  ·  Week {state['current_week']}  ·  GB = games behind, PD = point differential, PPG = points per game")
    embed.timestamp = datetime.utcnow()
    return embed


def build_schedule_embed(guild: discord.Guild, state: dict, matchups: list[tuple[str, str]], deadline: str, week: int) -> discord.Embed:
    embed = discord.Embed(
        title=f"🏀  VBL Schedule  |  Week {week}",
        color=EMBED_COLOR_CROSS,
    )
    embed.add_field(
        name="📅  Deadline",
        value=f"**{deadline}**",
        inline=False,
    )
    embed.add_field(name="\u200b", value="\u200b", inline=False)

    east_games, west_games, cross_games = [], [], []
    for team_a, team_b in matchups:
        tag = matchup_conference_tag(state, team_a, team_b)
        if tag == "EAST":
            east_games.append((team_a, team_b))
        elif tag == "WEST":
            west_games.append((team_a, team_b))
        else:
            cross_games.append((team_a, team_b))

    game_number = 1
    for label, games in (("EAST", east_games), ("WEST", west_games), ("EAST vs WEST", cross_games)):
        for team_a, team_b in games:
            emoji_a = get_team_emoji(guild, state, team_a)
            emoji_b = get_team_emoji(guild, state, team_b)
            embed.add_field(
                name=f"Game {game_number}  ·  {label}",
                value=f"{emoji_a}  **{team_name(state, team_a)}**   vs   **{team_name(state, team_b)}**  {emoji_b}",
                inline=False,
            )
            game_number += 1

    embed.set_footer(text=f"Virtual Basketball League  ·  {len(matchups)} games scheduled")
    embed.timestamp = datetime.utcnow()
    return embed


def build_team_stats_embed(guild: discord.Guild, state: dict, team_id: str) -> discord.Embed:
    """Advanced team statistics embed."""
    record = state["standings"][team_id]
    emoji = get_team_emoji(guild, state, team_id)
    
    embed = discord.Embed(
        title=f"{emoji} {team_name(state, team_id)} - Advanced Stats",
        color=EMBED_COLOR_INFO,
    )

    games = record["wins"] + record["losses"]
    if games == 0:
        embed.description = "No games played yet."
        return embed

    # Basic record
    pct = win_pct(record)
    embed.add_field(
        name="📊  Record",
        value=f"**{record['wins']}-{record['losses']}** (.{int(pct*1000):03d})",
        inline=False,
    )

    # Point stats
    ppg_val = ppg(record)
    ppg_a = ppg_allowed(record)
    pd = point_diff(record)
    pd_str = f"+{pd}" if pd > 0 else str(pd)
    embed.add_field(
        name="🎯  Scoring",
        value=f"PPG: **{ppg_val:.1f}** | PPGA: **{ppg_a:.1f}** | Diff: **{pd_str}**",
        inline=False,
    )

    # Streaks
    streaks = record["streaks"]
    streak_text = ""
    if streaks["current"] > 0:
        streak_text = f"🔥 **{streaks['current']} wins** in a row"
    elif streaks["current"] < 0:
        streak_text = f"❄️ **{abs(streaks['current'])} losses** in a row"
    else:
        streak_text = "No active streak"
    streak_text += f" | Best W: **{streaks['max_win']}** | Best L: **{streaks['max_loss']}**"
    embed.add_field(
        name="🔥  Streaks",
        value=streak_text,
        inline=False,
    )

    # Home/Away
    home_games = record["home_away"]["home_wins"] + record["home_away"]["home_losses"]
    away_games = record["home_away"]["away_wins"] + record["home_away"]["away_losses"]
    home_pct = record["home_away"]["home_wins"] / home_games if home_games > 0 else 0
    away_pct = record["home_away"]["away_wins"] / away_games if away_games > 0 else 0
    embed.add_field(
        name="🏠  Home/Away",
        value=f"Home: **{record['home_away']['home_wins']}-{record['home_away']['home_losses']}** (.{int(home_pct*1000):03d}) | Away: **{record['home_away']['away_wins']}-{record['home_away']['away_losses']}** (.{int(away_pct*1000):03d})",
        inline=False,
    )

    # Injuries
    injuries = state["team_data"][team_id]["injuries"]
    if injuries:
        injury_text = "\n".join([f"• {inj['name']} - {inj['status']}" for inj in injuries])
        embed.add_field(name="🚑  Injuries", value=injury_text, inline=False)

    embed.timestamp = datetime.utcnow()
    return embed


class VBL(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.state = load_state()

    vbl_group = app_commands.Group(
        name="vbl",
        description="Virtual Basketball League commands",
        default_permissions=discord.Permissions(administrator=True),
    )

    # SUBGROUP: Advanced Analytics
    analytics_group = app_commands.Group(
        name="analytics",
        description="Advanced team and league analytics",
        parent=vbl_group,
    )

    # SUBGROUP: Team Management
    team_group = app_commands.Group(
        name="team",
        description="Team management and data",
        parent=vbl_group,
    )

    # SUBGROUP: Playoffs
    playoff_group = app_commands.Group(
        name="playoff",
        description="Playoff management",
        parent=vbl_group,
    )

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, app_commands.MissingPermissions):
            message = "Locked to admins, boss man — every `/vbl` command needs server Administrator permission."
        else:
            message = f"Something broke running that, boss man: `{type(error).__name__}: {error}`"

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    async def get_schedule_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel = guild.get_channel(SCHEDULE_CHANNEL_ID)
        if channel is None:
            channel = discord.utils.get(guild.text_channels, name="game-schedule")
        return channel

    async def get_ping_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel = guild.get_channel(PING_CHANNEL_ID)
        if channel is None:
            channel = discord.utils.get(guild.text_channels, name="team-pings")
        return channel

    async def get_standings_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel = guild.get_channel(STANDINGS_CHANNEL_ID)
        if channel is None:
            channel = discord.utils.get(guild.text_channels, name="standings")
        return channel

    async def get_results_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel = guild.get_channel(RESULTS_CHANNEL_ID)
        if channel is None:
            channel = discord.utils.get(guild.text_channels, name="game-results")
        return channel

    async def refresh_standings_message(self, guild: discord.Guild) -> None:
        channel = await self.get_standings_channel(guild)
        if channel is None:
            return

        embed = build_standings_embed(guild, self.state)
        message_id = self.state.get("standings_message_id")

        if message_id:
            try:
                message = await channel.fetch_message(message_id)
                await message.edit(embed=embed)
                return
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                pass

        new_message = await channel.send(embed=embed)
        self.state["standings_message_id"] = new_message.id
        save_state(self.state)

    async def refresh_week_results_message(self, guild: discord.Guild) -> None:
        if not self.state["schedule_history"]:
            return

        week_entry = self.state["schedule_history"][-1]
        week = str(week_entry["week"])

        channel = await self.get_results_channel(guild)
        if channel is None:
            return

        embed = build_week_results_embed(guild, self.state, week_entry)
        message_id = self.state["results_message_ids"].get(week)

        if message_id:
            try:
                message = await channel.fetch_message(message_id)
                await message.edit(embed=embed)
                return
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                pass

        new_message = await channel.send(embed=embed)
        self.state["results_message_ids"][week] = new_message.id
        save_state(self.state)

    # ============================================================================
    # SCHEDULE & RESULTS COMMANDS
    # ============================================================================

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="post", description="Post the weekly schedule and notify all teams")
    @app_commands.describe(deadline="Deadline string, e.g. 'Sunday June 29th · 11:59 PM EST'")
    async def post(self, interaction: discord.Interaction, deadline: str):
        await interaction.response.defer(thinking=True)

        guild = interaction.guild
        team_ids = list(self.state["teams"].keys())
        if len(team_ids) < 2:
            await interaction.followup.send(
                f"Only {len(team_ids)} team(s) registered, boss man — add more with `/vbl addteam` before posting a schedule."
            )
            return

        bye_team_id = None
        if len(team_ids) % 2 == 1:
            bye_team_id = random.choice(team_ids)
            team_ids = [tid for tid in team_ids if tid != bye_team_id]

        matchups = generate_matchups(team_ids)
        week = self.state["current_week"] + 1

        self.state["current_week"] = week
        self.state["schedule_history"].append({
            "week": week,
            "deadline": deadline,
            "matchups": matchups,
            "bye": bye_team_id,
            "results": [],
        })
        save_state(self.state)

        embed = build_schedule_embed(guild, self.state, matchups, deadline, week)
        if bye_team_id:
            embed.add_field(
                name="💤  Bye Week",
                value=f"**{team_name(self.state, bye_team_id)}** sits this week out (odd team count).",
                inline=False,
            )

        schedule_channel = await self.get_schedule_channel(guild)
        if schedule_channel is None:
            await interaction.followup.send(
                "Couldn't find the schedule channel, boss man — check the channel ID or rename one to `game-schedule`."
            )
            return

        await schedule_channel.send(embed=embed)

        ping_channel = await self.get_ping_channel(guild)
        pinged_roles = set()
        if ping_channel:
            for team_a, team_b in matchups:
                for team_id in (team_a, team_b):
                    role = discord.utils.find(lambda r: r.name == team_name(self.state, team_id), guild.roles)
                    if role and role.id not in pinged_roles:
                        await ping_channel.send(
                            f"{role.mention} your matchup is live in Week {week}.",
                            allowed_mentions=discord.AllowedMentions(roles=True),
                        )
                        pinged_roles.add(role.id)

        fo_role = guild.get_role(FRANCHISE_OWNER_ROLE_ID)
        dm_count = 0
        if fo_role:
            for member in fo_role.members:
                member_team_id = None
                for team_id in team_ids:
                    role = discord.utils.find(lambda r: r.name == team_name(self.state, team_id), guild.roles)
                    if role and role in member.roles:
                        member_team_id = team_id
                        break

                personal_embed = build_schedule_embed(guild, self.state, matchups, deadline, week)
                if member_team_id:
                    for team_a, team_b in matchups:
                        if member_team_id in (team_a, team_b):
                            opponent_id = team_b if team_a == member_team_id else team_a
                            personal_embed.add_field(
                                name="🎯  Your Matchup",
                                value=f"**{team_name(self.state, member_team_id)}** vs **{team_name(self.state, opponent_id)}**",
                                inline=False,
                            )
                            break

                try:
                    await member.send(embed=personal_embed)
                    dm_count += 1
                except discord.Forbidden:
                    continue

        ping_note = f"in {ping_channel.mention}" if ping_channel else "— couldn't find the ping channel, check the ID"
        await interaction.followup.send(
            f"✅ Week {week} posted to {schedule_channel.mention}. "
            f"{len(pinged_roles)} team roles pinged {ping_note}, {dm_count} franchise owners DM'd."
        )

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="nextweek", description="Generate and post next week's schedule")
    @app_commands.describe(deadline="Deadline string for the upcoming week")
    async def nextweek(self, interaction: discord.Interaction, deadline: str):
        await self.post.callback(self, interaction, deadline)

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="setdeadline", description="Update the deadline for the current week")
    @app_commands.describe(deadline="New deadline string")
    async def setdeadline(self, interaction: discord.Interaction, deadline: str):
        if not self.state["schedule_history"]:
            await interaction.response.send_message("No schedule posted yet, boss man — run `/vbl post` first.")
            return

        self.state["schedule_history"][-1]["deadline"] = deadline
        save_state(self.state)

        await interaction.response.send_message(f"✅ Deadline updated to **{deadline}** for Week {self.state['current_week']}.")

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="reroll", description="Reroll the current week's matchups")
    async def reroll(self, interaction: discord.Interaction):
        if not self.state["schedule_history"]:
            await interaction.response.send_message("Nothing to reroll, boss man — run `/vbl post` first.")
            return

        await interaction.response.defer(thinking=True)

        guild = interaction.guild
        team_ids = list(self.state["teams"].keys())

        bye_team_id = None
        if len(team_ids) % 2 == 1:
            bye_team_id = random.choice(team_ids)
            team_ids = [tid for tid in team_ids if tid != bye_team_id]

        matchups = generate_matchups(team_ids)
        deadline = self.state["schedule_history"][-1]["deadline"]
        week = self.state["current_week"]

        self.state["schedule_history"][-1]["matchups"] = matchups
        self.state["schedule_history"][-1]["results"] = []
        self.state["schedule_history"][-1]["bye"] = bye_team_id
        self.state["results_message_ids"].pop(str(week), None)
        save_state(self.state)

        embed = build_schedule_embed(guild, self.state, matchups, deadline, week)
        if bye_team_id:
            embed.add_field(
                name="💤  Bye Week",
                value=f"**{team_name(self.state, bye_team_id)}** sits this week out (odd team count).",
                inline=False,
            )

        schedule_channel = await self.get_schedule_channel(guild)
        if schedule_channel:
            await schedule_channel.send(content="🔁 **Matchups rerolled:**", embed=embed)

        ping_channel = await self.get_ping_channel(guild)
        pinged_roles = set()
        if ping_channel:
            for team_a, team_b in matchups:
                for team_id in (team_a, team_b):
                    role = discord.utils.find(lambda r: r.name == team_name(self.state, team_id), guild.roles)
                    if role and role.id not in pinged_roles:
                        await ping_channel.send(
                            f"🔁  {role.mention} your matchup changed for Week {week}.",
                            allowed_mentions=discord.AllowedMentions(roles=True),
                        )
                        pinged_roles.add(role.id)

        await interaction.followup.send(f"✅ Week {week} matchups rerolled and reposted. {len(pinged_roles)} teams re-pinged.")

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="result", description="Report a match result and update standings")
    @app_commands.describe(
        winner="Name of the winning team (e.g. 'Boston Celtics' or 'okc')",
        loser="Name of the losing team (e.g. 'Atlanta Hawks' or 'mia')",
        score="Final score, e.g. '102-98' (required — used for point differential)",
    )
    async def result(self, interaction: discord.Interaction, winner: str, loser: str, score: str):
        await interaction.response.defer(thinking=True)

        try:
            winner_id = find_team_id_by_name(self.state, winner)
            loser_id = find_team_id_by_name(self.state, loser)

            if winner_id is None:
                await interaction.followup.send(
                    f"❌ Couldn't match `{winner}` to a team, boss man — check the spelling or use a 3-letter code like `okc`."
                )
                return
            if loser_id is None:
                await interaction.followup.send(
                    f"❌ Couldn't match `{loser}` to a team, boss man — check the spelling or use a 3-letter code like `mia`."
                )
                return
            if winner_id == loser_id:
                await interaction.followup.send("❌ Winner and loser can't be the same team, boss man.")
                return

            parsed = parse_score(score)
            if parsed is None:
                await interaction.followup.send(
                    f"❌ Couldn't read `{score}` as a score, boss man — use the format `102-98`."
                )
                return
            winner_points, loser_points = parsed

            guild = interaction.guild
            record_result(self.state, winner_id, loser_id, winner_points, loser_points)

            if self.state["schedule_history"]:
                self.state["schedule_history"][-1].setdefault("results", []).append({
                    "winner": winner_id,
                    "loser": loser_id,
                    "winner_points": winner_points,
                    "loser_points": loser_points,
                })

            save_state(self.state)
            await self.refresh_week_results_message(guild)
            await self.refresh_standings_message(guild)

            winner_record = self.state["standings"][winner_id]
            loser_record = self.state["standings"][loser_id]
            standings_channel = await self.get_standings_channel(guild)
            results_channel = await self.get_results_channel(guild)

            standings_mention = standings_channel.mention if standings_channel else "#standings"
            results_mention = results_channel.mention if results_channel else "#game-results"

            await interaction.followup.send(
                f"✅ Logged: **{team_name(self.state, winner_id)}** {winner_points}, **{team_name(self.state, loser_id)}** {loser_points}. "
                f"({team_name(self.state, winner_id)} now {winner_record['wins']}-{winner_record['losses']}, "
                f"{team_name(self.state, loser_id)} now {loser_record['wins']}-{loser_record['losses']}). "
                f"Week results in {results_mention}, standings in {standings_mention}."
            )

        except discord.Forbidden:
            await interaction.followup.send(
                "❌ Result logged in state, but I'm missing permissions, boss man — check my role permissions."
            )
        except Exception as e:
            await interaction.followup.send(
                f"❌ Something broke logging that result, boss man: `{type(e).__name__}: {e}`"
            )

    # ============================================================================
    # NEW FEATURE #1: REMOVE RESULT
    # ============================================================================

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="removeresult", description="Remove the last result or undo a specific game")
    @app_commands.describe(
        game_number="Optional: game number to remove from the current week (leave blank for most recent)"
    )
    async def removeresult(self, interaction: discord.Interaction, game_number: int = None):
        await interaction.response.defer(thinking=True)

        if not self.state["schedule_history"]:
            await interaction.followup.send("❌ No games recorded yet, boss man.")
            return

        week_entry = self.state["schedule_history"][-1]
        results = week_entry.get("results", [])

        if not results:
            await interaction.followup.send("❌ No results in the current week, boss man.")
            return

        # Remove last result or specific one
        if game_number is None:
            result_to_remove = results.pop()
        else:
            if game_number < 1 or game_number > len(results):
                await interaction.followup.send(f"❌ Game number {game_number} not found, boss man.")
                return
            result_to_remove = results.pop(game_number - 1)

        # Undo the result
        if undo_result(self.state, result_to_remove):
            save_state(self.state)
            guild = interaction.guild
            await self.refresh_week_results_message(guild)
            await self.refresh_standings_message(guild)

            winner_name = team_name(self.state, result_to_remove["winner"])
            loser_name = team_name(self.state, result_to_remove["loser"])
            winner_pts = result_to_remove.get("winner_points", "?")
            loser_pts = result_to_remove.get("loser_points", "?")

            await interaction.followup.send(
                f"✅ Result removed: **{winner_name}** {winner_pts} def. **{loser_name}** {loser_pts}. Standings updated."
            )
        else:
            await interaction.followup.send("❌ Failed to undo result, boss man — check the data.")

    # ============================================================================
    # NEW FEATURE #2: TEAM MANAGEMENT (Injuries, Trades)
    # ============================================================================

    @app_commands.checks.has_permissions(administrator=True)
    @team_group.command(name="addinjury", description="Report a player injury for a team")
    @app_commands.describe(
        team="Team name or code",
        player_name="Name of the injured player",
        status="Injury status (e.g., 'Out for Season', 'Week 2 Return', 'Day-to-Day')",
    )
    async def addinjury(self, interaction: discord.Interaction, team: str, player_name: str, status: str):
        team_id = find_team_id_by_name(self.state, team)
        if team_id is None:
            await interaction.response.send_message(f"❌ Couldn't find team `{team}`, boss man.")
            return

        self.state["team_data"][team_id]["injuries"].append({
            "name": player_name,
            "status": status,
            "date": datetime.utcnow().isoformat(),
        })
        save_state(self.state)

        await interaction.response.send_message(
            f"✅ Added injury: **{player_name}** ({status}) for **{team_name(self.state, team_id)}**."
        )

    @app_commands.checks.has_permissions(administrator=True)
    @team_group.command(name="clearinjuries", description="Clear all injuries for a team")
    @app_commands.describe(team="Team name or code")
    async def clearinjuries(self, interaction: discord.Interaction, team: str):
        team_id = find_team_id_by_name(self.state, team)
        if team_id is None:
            await interaction.response.send_message(f"❌ Couldn't find team `{team}`, boss man.")
            return

        self.state["team_data"][team_id]["injuries"] = []
        save_state(self.state)

        await interaction.response.send_message(f"✅ Cleared all injuries for **{team_name(self.state, team_id)}**.")

    @team_group.command(name="stats", description="View advanced team statistics")
    @app_commands.describe(team="Team name or code")
    async def teamstats(self, interaction: discord.Interaction, team: str):
        team_id = find_team_id_by_name(self.state, team)
        if team_id is None:
            await interaction.response.send_message(f"❌ Couldn't find team `{team}`, boss man.")
            return

        embed = build_team_stats_embed(interaction.guild, self.state, team_id)
        await interaction.response.send_message(embed=embed)

    @app_commands.checks.has_permissions(administrator=True)
    @team_group.command(name="trade", description="Record a trade between two teams")
    @app_commands.describe(
        team_a="First team",
        team_b="Second team",
        description="Brief description of the trade",
    )
    async def trade(self, interaction: discord.Interaction, team_a: str, team_b: str, description: str):
        team_a_id = find_team_id_by_name(self.state, team_a)
        team_b_id = find_team_id_by_name(self.state, team_b)

        if team_a_id is None or team_b_id is None:
            await interaction.response.send_message("❌ Couldn't find one or both teams, boss man.")
            return

        trade_record = {
            "date": datetime.utcnow().isoformat(),
            "week": self.state["current_week"],
            "team_a": team_a_id,
            "team_b": team_b_id,
            "description": description,
        }

        self.state["team_data"][team_a_id]["trades"].append(trade_record)
        self.state["team_data"][team_b_id]["trades"].append(trade_record)
        save_state(self.state)

        await interaction.response.send_message(
            f"✅ Trade recorded: **{team_name(self.state, team_a_id)}** <-> **{team_name(self.state, team_b_id)}**: {description}"
        )

    # ============================================================================
    # NEW FEATURE #3: AWARDS SYSTEM
    # ============================================================================

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="giveaward", description="Give an award to a team")
    @app_commands.describe(
        team="Team name or code",
        award="Type of award",
    )
    @app_commands.choices(award=[
        app_commands.Choice(name="MVP - Most Valuable Player", value="MVP"),
        app_commands.Choice(name="DPOY - Defensive Player of the Year", value="DPOY"),
        app_commands.Choice(name="MIP - Most Improved Player", value="MIP"),
        app_commands.Choice(name="ROTY - Rookie of the Year", value="ROTY"),
    ])
    async def giveaward(self, interaction: discord.Interaction, team: str, award: app_commands.Choice[str]):
        team_id = find_team_id_by_name(self.state, team)
        if team_id is None:
            await interaction.response.send_message(f"❌ Couldn't find team `{team}`, boss man.")
            return

        award_text = award.name.split(" - ")[0]  # Get "MVP", "DPOY", etc.
        self.state["team_data"][team_id]["awards"].append({
            "award": award_text,
            "date": datetime.utcnow().isoformat(),
            "season": self.state["current_week"],
        })
        save_state(self.state)

        await interaction.response.send_message(
            f"🏆 **{team_name(self.state, team_id)}** awarded **{award.name}**!"
        )

    @vbl_group.command(name="awards", description="View all awards given out")
    async def awards(self, interaction: discord.Interaction):
        embed = discord.Embed(title="🏆  VBL Awards", color=EMBED_COLOR_SUCCESS)

        award_map = {}
        for team_id, data in self.state["team_data"].items():
            for award in data["awards"]:
                if award["award"] not in award_map:
                    award_map[award["award"]] = []
                award_map[award["award"]].append(team_name(self.state, team_id))

        if not award_map:
            embed.description = "_No awards given yet, boss man._"
        else:
            for award_type, teams in award_map.items():
                embed.add_field(name=award_type, value="\n".join(f"• {t}" for t in teams), inline=False)

        await interaction.response.send_message(embed=embed)

    # ============================================================================
    # NEW FEATURE #4: PLAYOFFS SYSTEM
    # ============================================================================

    @app_commands.checks.has_permissions(administrator=True)
    @playoff_group.command(name="start", description="Initialize the playoff bracket")
    @app_commands.describe(format="Playoff format (single elimination, best of 3/5/7)")
    @app_commands.choices(format=[
        app_commands.Choice(name="Single Elimination", value="SINGLE_ELIM"),
        app_commands.Choice(name="Best of 3", value="BEST_OF_3"),
        app_commands.Choice(name="Best of 5", value="BEST_OF_5"),
        app_commands.Choice(name="Best of 7", value="BEST_OF_7"),
    ])
    async def startplayoffs(self, interaction: discord.Interaction, format: app_commands.Choice[str]):
        if self.state["playoffs_enabled"]:
            await interaction.response.send_message("❌ Playoffs already started, boss man.")
            return

        self.state["playoffs_enabled"] = True
        self.state["playoffs_bracket"] = {
            "format": format.value,
            "rounds": [],
            "started_week": self.state["current_week"],
        }

        # Seed bracket with top teams from each conference
        east_teams = ranked_team_ids(self.state, conference_pool(self.state, "EAST"))[:2]
        west_teams = ranked_team_ids(self.state, conference_pool(self.state, "WEST"))[:2]

        for team_id in east_teams + west_teams:
            self.state["team_data"][team_id]["playoff_seed"] = len([t for t in east_teams + west_teams if t == team_id])

        save_state(self.state)

        teams_str = "\n".join([f"• {team_name(self.state, t)}" for t in east_teams + west_teams])
        await interaction.response.send_message(
            f"✅ Playoffs started (**{format.name}**)!\n\n**Seeded Teams:**\n{teams_str}"
        )

    @playoff_group.command(name="bracket", description="View the current playoff bracket")
    async def playoff_bracket(self, interaction: discord.Interaction):
        if not self.state["playoffs_enabled"]:
            await interaction.response.send_message("❌ Playoffs haven't started yet, boss man.")
            return

        embed = discord.Embed(title="🏆  Playoff Bracket", color=EMBED_COLOR_PLAYOFF)
        bracket = self.state["playoffs_bracket"]
        embed.add_field(name="Format", value=bracket["format"], inline=False)
        embed.add_field(name="Started", value=f"Week {bracket['started_week']}", inline=False)

        await interaction.response.send_message(embed=embed)

    # ============================================================================
    # NEW FEATURE #5: ADVANCED ANALYTICS
    # ============================================================================

    @analytics_group.command(name="league", description="View league-wide statistics")
    async def league_analytics(self, interaction: discord.Interaction):
        embed = discord.Embed(title="📈  League Analytics", color=EMBED_COLOR_INFO)

        teams = self.state["standings"]
        if not teams:
            embed.description = "_No teams yet, boss man._"
            await interaction.response.send_message(embed=embed)
            return

        # Aggregate stats
        total_games = sum(r["wins"] for r in teams.values())
        total_points = sum(r["points_for"] for r in teams.values())
        avg_ppg = total_points / (total_games * 2) if total_games > 0 else 0

        # Find leaders
        highest_ppg = max((ppg(r), t) for t, r in teams.items())
        lowest_ppg_allowed = min((ppg_allowed(r), t) for t, r in teams.items())
        best_record = max((r["wins"], t) for t, r in teams.items())

        embed.add_field(name="📊  Overall Stats", value=f"Total Games: **{total_games}**\nAvg PPG: **{avg_ppg:.1f}**", inline=False)
        embed.add_field(
            name="🏆  League Leaders",
            value=f"Highest PPG: **{team_name(self.state, highest_ppg[1])}** ({highest_ppg[0]:.1f})\n"
                  f"Best Defense: **{team_name(self.state, lowest_ppg_allowed[1])}** ({lowest_ppg_allowed[0]:.1f} PPGA)\n"
                  f"Best Record: **{team_name(self.state, best_record[1])}** ({best_record[0]} wins)",
            inline=False,
        )

        await interaction.response.send_message(embed=embed)

    @analytics_group.command(name="matchups", description="Show head-to-head records between two teams")
    @app_commands.describe(team_a="First team", team_b="Second team")
    async def matchups(self, interaction: discord.Interaction, team_a: str, team_b: str):
        team_a_id = find_team_id_by_name(self.state, team_a)
        team_b_id = find_team_id_by_name(self.state, team_b)

        if team_a_id is None or team_b_id is None:
            await interaction.response.send_message("❌ Couldn't find one or both teams, boss man.")
            return

        a_wins, b_wins = head_to_head_record(team_a_id, team_b_id, self.state)

        embed = discord.Embed(
            title=f"{team_name(self.state, team_a_id)} vs {team_name(self.state, team_b_id)}",
            color=EMBED_COLOR_INFO,
        )
        embed.add_field(name="Series Record", value=f"**{a_wins}** - **{b_wins}**", inline=False)

        await interaction.response.send_message(embed=embed)

    # ============================================================================
    # TEAM MANAGEMENT COMMANDS
    # ============================================================================

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="addteam", description="Add a new team to the league")
    @app_commands.describe(
        name="Full team name, e.g. 'Las Vegas Aces'",
        conference="Conference to assign the team to",
        emoji_name="Optional: exact name of a server emoji to use as this team's logo",
    )
    @app_commands.choices(conference=[
        app_commands.Choice(name="Eastern", value="EAST"),
        app_commands.Choice(name="Western", value="WEST"),
        app_commands.Choice(name="Unassigned", value="NONE"),
    ])
    async def addteam(
        self,
        interaction: discord.Interaction,
        name: str,
        conference: app_commands.Choice[str],
        emoji_name: str | None = None,
    ):
        name = name.strip()
        if not name:
            await interaction.response.send_message("Team name can't be empty, boss man.")
            return

        if any(info["name"].lower() == name.lower() for info in self.state["teams"].values()):
            await interaction.response.send_message(f"**{name}** is already in the league, boss man.")
            return

        team_id = slugify_team_id(name)
        while team_id in self.state["teams"]:
            team_id = f"{team_id}-{uuid.uuid4().hex[:4]}"

        self.state["teams"][team_id] = {
            "name": name,
            "emoji_name": emoji_name.strip() if emoji_name else None,
            "conference": None if conference.value == "NONE" else conference.value,
        }
        self.state["standings"][team_id] = default_record()
        self.state["team_data"][team_id] = default_team_data()
        save_state(self.state)

        await self.refresh_standings_message(interaction.guild)

        conf_label = {"EAST": "Eastern Conference", "WEST": "Western Conference", "NONE": "Unassigned"}[conference.value]
        await interaction.response.send_message(
            f"✅ Added **{name}** to the league, boss man — {conf_label}. ID: `{team_id}`. "
            f"They'll show up in the next `/vbl post`."
        )

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="removeteam", description="Remove a team from the league")
    @app_commands.describe(team="Team name or code to remove, e.g. 'Boston Celtics' or 'bos'")
    async def removeteam(self, interaction: discord.Interaction, team: str):
        team_id = find_team_id_by_name(self.state, team)
        if team_id is None:
            await interaction.response.send_message(
                f"Couldn't match `{team}` to a team, boss man — check the spelling."
            )
            return

        removed_name = team_name(self.state, team_id)
        del self.state["teams"][team_id]
        self.state["standings"].pop(team_id, None)
        self.state["team_data"].pop(team_id, None)
        for record in self.state["standings"].values():
            record["head_to_head"].pop(team_id, None)
        save_state(self.state)

        await self.refresh_standings_message(interaction.guild)

        await interaction.response.send_message(
            f"✅ Removed **{removed_name}** from the league, boss man. Past results stay on the books."
        )

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="teams", description="List every team currently in the league")
    async def teams(self, interaction: discord.Interaction):
        guild = interaction.guild
        if not self.state["teams"]:
            await interaction.response.send_message("No teams registered, boss man — add one with `/vbl addteam`.")
            return

        embed = discord.Embed(title=f"🏀  VBL Teams  ({len(self.state['teams'])})", color=EMBED_COLOR_CROSS)
        for label, conf_value in (("Eastern Conference", "EAST"), ("Western Conference", "WEST"), ("Unassigned", None)):
            ids = sorted(
                (tid for tid, info in self.state["teams"].items() if info.get("conference") == conf_value),
                key=lambda tid: team_name(self.state, tid),
            )
            if not ids:
                continue
            lines = [f"{get_team_emoji(guild, self.state, tid)} **{team_name(self.state, tid)}**  ·  `{tid}`" for tid in ids]
            embed.add_field(name=label, value="\n".join(lines), inline=False)

        await interaction.response.send_message(embed=embed)

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="resetstandings", description="Wipe all standings back to 0-0 — irreversible")
    @app_commands.describe(confirm="Type CONFIRM exactly to wipe all records")
    async def resetstandings(self, interaction: discord.Interaction, confirm: str):
        if confirm != "CONFIRM":
            await interaction.response.send_message(
                "Not running that blind, boss man — type `/vbl resetstandings confirm:CONFIRM` exactly."
            )
            return

        await interaction.response.defer(thinking=True)

        try:
            reset_standings(self.state)
            save_state(self.state)

            guild = interaction.guild
            await self.refresh_standings_message(guild)

            await interaction.followup.send(
                f"✅ Standings wiped, boss man. All {len(self.state['teams'])} teams back to 0-0."
            )
        except Exception as e:
            await interaction.followup.send(f"❌ Reset failed, boss man: `{type(e).__name__}: {e}`")

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="setweek", description="Change the current week number")
    @app_commands.describe(week="New week number to set (e.g., 1, 5, 10, etc.)")
    async def setweek(self, interaction: discord.Interaction, week: int):
        if week < 0:
            await interaction.response.send_message("Week number can't be negative, boss man.")
            return

        old_week = self.state["current_week"]
        self.state["current_week"] = week
        save_state(self.state)

        await interaction.response.send_message(
            f"✅ Week changed from **{old_week}** to **{week}**, boss man."
        )

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="standings", description="Force-refresh the standings embed")
    async def standings(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        try:
            await self.refresh_standings_message(interaction.guild)
            await interaction.followup.send("✅ Standings refreshed.")
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ Missing permissions in the standings channel, boss man — check my role permissions."
            )
        except Exception as e:
            await interaction.followup.send(f"❌ Refresh failed, boss man: `{type(e).__name__}: {e}`")

    @app_commands.checks.has_permissions(administrator=True)
    @vbl_group.command(name="status", description="Show current VBL state and emoji cache status")
    async def status(self, interaction: discord.Interaction):
        guild = interaction.guild
        teams = self.state["teams"]
        matched = sum(
            1 for tid, info in teams.items()
            if info.get("emoji_name") and any(e.name == info["emoji_name"] for e in guild.emojis)
        )
        total = len(teams)
        total_games = sum(r["wins"] for r in self.state["standings"].values())

        embed = discord.Embed(title="VBL Status", color=EMBED_COLOR_CROSS)
        embed.add_field(name="Current Week", value=str(self.state["current_week"]), inline=True)
        embed.add_field(name="Teams Registered", value=str(total), inline=True)
        embed.add_field(name="Emoji Logos Matched", value=f"{matched}/{total}", inline=True)
        embed.add_field(name="Games Played", value=str(total_games), inline=True)
        embed.add_field(name="Playoffs Enabled", value="✅ Yes" if self.state["playoffs_enabled"] else "❌ No", inline=True)

        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(VBL(bot))
