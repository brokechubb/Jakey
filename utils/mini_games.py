"""Mini-games system with crypto rewards via FatTips.

Games:
  Instant:   play_slots, play_limbo, play_coin_flip_streak
  Interactive: start_word_scramble, start_math_blitz, start_riddle
"""

import asyncio
import random
import re
import time
import logging
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)

# ─── Word pools ───────────────────────────────────────────────────────────────

SCRAMBLE_WORDS = [
    "adventure", "asteroid", "backpack", "balcony", "bamboo", "basketball",
    "blizzard", "butterfly", "cactus", "campfire", "carousel", "castle",
    "champion", "chocolate", "cinnamon", "compass", "computer", "confetti",
    "crystal", "dinosaur", "dolphin", "dragonfly", "earthquake", "elephant",
    "emergency", "fireworks", "flamingo", "forest", "fountain", "freedom",
    "galaxy", "giraffe", "glacier", "gravity", "harbor", "hedgehog",
    "helicopter", "horizon", "hurricane", "igloo", "jellyfish", "jubilee",
    "kangaroo", "ketchup", "kingdom", "labyrinth", "lantern", "lavender",
    "lemonade", "lightning", "lighthouse", "marshmallow", "meadow",
    "meteor", "midnight", "monsoon", "mountain", "mushroom", "nebula",
    "nightingale", "obelisk", "octopus", "orchard", "origami", "oxygen",
    "paddleboard", "pancake", "parachute", "parliament", "penguin",
    "peppermint", "phantom", "pharaoh", "pilot", "pineapple", "planet",
    "platypus", "playground", "popcorn", "porcupine", "pyramid", "quartz",
    "quicksand", "rainbow", "rattlesnake", "ribbon", "robot", "sapphire",
    "satellite", "scarecrow", "skyscraper", "snowflake", "spaceship",
    "spectrum", "stadium", "starlight", "storm", "submarine", "sunflower",
    "sunshine", "sunset", "thunder", "tornado", "treasure", "triangle",
    "tropical", "tumbleweed", "umbrella", "underground", "unicorn",
    "vacation", "volcano", "waterfall", "whisper", "wilderness", "windmill",
    "wizard", "wonder", "yogurt", "zeppelin", "zipline",
]

RIDDLES = [
    {"q": "I speak without a mouth and hear without ears. I have no body, but I come alive with wind. What am I?", "a": "echo"},
    {"q": "You measure my life in hours and I serve you by expiring. I'm quick when I'm thin and slow when I'm thick. What am I?", "a": "candle"},
    {"q": "I have cities, but no houses. I have mountains, but no trees. I have water, but no fish. What am I?", "a": "map"},
    {"q": "What is seen in the middle of March and April that can't be seen at the beginning or end of either month?", "a": "r"},
    {"q": "You see a boat filled with people. It has not sunk, but when you look again you don't see a single person on the boat. Why?", "a": "they were all married"},
    {"q": "What English word has three consecutive double letters?", "a": "bookkeeper"},
    {"q": "I come from a mine and get surrounded by wood always. Everyone uses me. What am I?", "a": "pencil lead"},
    {"q": "What disappears as soon as you say its name?", "a": "silence"},
    {"q": "I have keys, but no locks. I have a space, but no room. You can enter, but you can't go outside. What am I?", "a": "keyboard"},
    {"q": "First you eat me, then you get eaten. What am I?", "a": "fishhook"},
    {"q": "What gets wet while drying?", "a": "towel"},
    {"q": "I am easy to lift, but hard to throw. What am I?", "a": "feather"},
    {"q": "The person who makes it has no need of it; the person who buys it has no use for it. The person who uses it can neither see nor feel it. What is it?", "a": "coffin"},
    {"q": "What goes through cities and fields, but never moves?", "a": "road"},
    {"q": "I have branches, but no fruit, trunk, or leaves. What am I?", "a": "bank"},
    {"q": "The more of this there is, the less you see. What is it?", "a": "darkness"},
    {"q": "Where does today come before yesterday?", "a": "dictionary"},
    {"q": "What has to be broken before you can use it?", "a": "egg"},
    {"q": "I'm tall when I'm young, and I'm short when I'm old. What am I?", "a": "candle"},
    {"q": "What month of the year has 28 days?", "a": "all of them"},
    {"q": "What has many keys but can't open a single lock?", "a": "piano"},
    {"q": "What has hands but can't clap?", "a": "clock"},
    {"q": "What can travel around the world while staying in a corner?", "a": "stamp"},
    {"q": "What gets bigger the more you take away?", "a": "hole"},
    {"q": "I shave every day, but my beard stays the same. What am I?", "a": "barber"},
    {"q": "What has a head and a tail but no body?", "a": "coin"},
    {"q": "What can you catch, but not throw?", "a": "cold"},
    {"q": "What starts with a T, ends with a T, and has T in it?", "a": "teapot"},
    {"q": "What is so fragile that saying its name breaks it?", "a": "silence"},
    {"q": "I follow you all day long, but when the night or rain comes, I am all gone. What am I?", "a": "shadow"},
]

# ─── Slot machine config ──────────────────────────────────────────────────────

SLOT_SYMBOLS = ["\U0001f352", "\U0001f36c", "\U0001f347", "\U0001f349", "\U0001f380", "\U00002b50", "\U0001f4b0"]
SLOT_WEIGHTS = [25, 22, 18, 15, 10, 7, 3]
SLOT_PAYOUTS = {
    "\U0001f352": 2,
    "\U0001f36c": 2.5,
    "\U0001f347": 3,
    "\U0001f349": 4,
    "\U0001f380": 5,
    "\U00002b50": 8,
    "\U0001f4b0": 15,
}


class MiniGameManager:
    """Manages state for all mini-games across channels."""

    def __init__(self):
        self._interactive_games: Dict[str, dict] = {}
        self._game_history: Dict[str, list] = {}

    def has_active_game(self, channel_id: str) -> bool:
        game = self._interactive_games.get(channel_id)
        if not game:
            return False
        if time.time() - game["start_time"] > game.get("timeout", 30):
            del self._interactive_games[channel_id]
            return False
        return True

    def get_game(self, channel_id: str) -> Optional[dict]:
        return self._interactive_games.get(channel_id)

    def clear_game(self, channel_id: str):
        self._interactive_games.pop(channel_id, None)

    # ─── Instant: Slots ───────────────────────────────────────────────────

    def play_slots(self) -> dict:
        """Spin the slot machine. Returns result with reels and payout multiplier."""
        reels = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=3)

        multiplier = 0.0
        if reels[0] == reels[1] == reels[2]:
            multiplier = SLOT_PAYOUTS[reels[0]]
        elif reels[0] == reels[1] or reels[1] == reels[2] or reels[0] == reels[2]:
            multiplier = 0.5

        return {"reels": reels, "multiplier": multiplier, "jackpot": reels[0] == reels[1] == reels[2]}

    # ─── Instant: Limbo ───────────────────────────────────────────────────

    @staticmethod
    def _crash_point() -> float:
        r = random.random()
        if r < 0.02:
            return 1.00
        return max(1.00, round(0.99 / (1 - r), 2))

    def play_limbo(self, target: float) -> dict:
        """Pick a target multiplier (1.01x+). Random crash point. Win if crash >= target."""
        target = max(1.01, min(100.0, target))
        crash = self._crash_point()
        won = crash >= target
        return {"target": target, "crash": crash, "won": won, "payout_multiplier": target if won else 0}

    # ─── Instant: Coin Flip Streak ────────────────────────────────────────

    def play_coin_flip_streak(self, choice: str, max_flips: int = 10) -> dict:
        """Flip coins until wrong or max_flips reached. Streak multiplier grows."""
        choice = choice.lower().strip()
        if choice not in ("heads", "tails"):
            return {"error": "Pick heads or tails!"}

        flips = []
        streak = 0
        for _ in range(max_flips):
            result = random.choice(["heads", "tails"])
            flips.append(result)
            if result == choice:
                streak += 1
            else:
                break

        # Payout: exponential — 1.2^streak, capped
        multiplier = round(min(1.2 ** streak, 8.0), 2) if streak > 0 else 0

        return {
            "choice": choice,
            "flips": flips,
            "streak": streak,
            "payout_multiplier": multiplier,
        }

    # ─── Interactive: Word Scramble ──────────────────────────────────────

    def start_word_scramble(self, channel_id: str) -> dict:
        word = random.choice(SCRAMBLE_WORDS)
        scrambled = list(word)
        while "".join(scrambled) == word:
            random.shuffle(scrambled)
        scrambled = "".join(scrambled)

        self._interactive_games[channel_id] = {
            "type": "word_scramble",
            "answer": word,
            "display": scrambled,
            "start_time": time.time(),
            "timeout": 30,
            "hint": f"{len(word)} letters, starts with '{word[0]}'",
        }
        return self._interactive_games[channel_id]

    # ─── Interactive: Math Blitz ─────────────────────────────────────────

    def start_math_blitz(self, channel_id: str) -> dict:
        ops = ["+", "-", "*"]
        a = random.randint(5, 50)
        b = random.randint(2, 20)
        op = random.choice(ops)

        if op == "+":
            answer = a + b
        elif op == "-":
            answer = a - b
        else:
            a = random.randint(3, 15)
            b = random.randint(3, 15)
            answer = a * b

        problem = f"{a} {op} {b}"

        self._interactive_games[channel_id] = {
            "type": "math_blitz",
            "answer": str(answer),
            "display": problem,
            "start_time": time.time(),
            "timeout": 20,
            "hint": None,
        }
        return self._interactive_games[channel_id]

    # ─── Interactive: Riddle ─────────────────────────────────────────────

    def start_riddle(self, channel_id: str) -> dict:
        riddle = random.choice(RIDDLES)

        self._interactive_games[channel_id] = {
            "type": "riddle",
            "answer": riddle["a"],
            "display": riddle["q"],
            "start_time": time.time(),
            "timeout": 45,
            "hint": f"The answer starts with '{riddle['a'][0]}'",
        }
        return self._interactive_games[channel_id]

    # ─── Answer checking for interactive games ───────────────────────────

    def check_answer(self, channel_id: str, user_answer: str) -> Tuple[bool, str, str]:
        """Check if user_answer is correct for the active game.

        Returns: (is_correct, correct_answer, game_type)
        """
        game = self._interactive_games.get(channel_id)
        if not game:
            return False, "", ""

        if time.time() - game["start_time"] > game["timeout"]:
            correct = game["answer"]
            game_type = game["type"]
            self.clear_game(channel_id)
            return False, correct, game_type

        user_lower = user_answer.strip().lower()
        correct_lower = game["answer"].lower()

        is_correct = (
            user_lower == correct_lower
            or user_lower in correct_lower
            or correct_lower in user_lower
        )

        if is_correct:
            correct = game["answer"]
            game_type = game["type"]
            self.clear_game(channel_id)
            return True, correct, game_type

        return False, "", game["type"]
