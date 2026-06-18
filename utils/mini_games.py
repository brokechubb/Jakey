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

    # ─── Instant: Hi-Lo ───────────────────────────────────────────────────

    def play_hilo(self, choice: str) -> dict:
        """Guess if the next roll (1-100) is higher or lower than the base roll (15-85)."""
        choice = choice.lower().strip()
        if choice in ("hi", "higher"):
            choice_norm = "higher"
        elif choice in ("lo", "lower"):
            choice_norm = "lower"
        else:
            return {"error": "Invalid choice! Please guess 'higher' (or 'hi') or 'lower' (or 'lo')."}

        base_num = random.randint(15, 85)
        next_num = random.randint(1, 100)
        while next_num == base_num:
            next_num = random.randint(1, 100)

        won = (choice_norm == "higher" and next_num > base_num) or (choice_norm == "lower" and next_num < base_num)

        # Calculate dynamic fair multiplier with a 5% house edge
        if choice_norm == "higher":
            prob = (100 - base_num) / 100
        else:
            prob = base_num / 100

        multiplier = round(min(5.0, max(1.1, 0.95 / prob)), 2) if won else 0.0

        return {
            "base_num": base_num,
            "next_num": next_num,
            "choice": choice_norm,
            "won": won,
            "multiplier": multiplier
        }

    # ─── Instant: Rock-Paper-Scissors (RPS) ───────────────────────────────────

    def play_rps(self, choice: str) -> dict:
        """Play Rock-Paper-Scissors against Jakey."""
        choice = choice.lower().strip()
        if choice in ("r", "rock"):
            user_pick = "rock"
        elif choice in ("p", "paper"):
            user_pick = "paper"
        elif choice in ("s", "scissors"):
            user_pick = "scissors"
        else:
            return {"error": "Invalid choice! Please pick rock, paper, or scissors."}

        jakey_pick = random.choice(["rock", "paper", "scissors"])
        emojis = {"rock": "✊", "paper": "✋", "scissors": "✌️"}

        if user_pick == jakey_pick:
            result = "draw"
            multiplier = 0.5  # Return half as consolation
        elif (
            (user_pick == "rock" and jakey_pick == "scissors")
            or (user_pick == "paper" and jakey_pick == "rock")
            or (user_pick == "scissors" and jakey_pick == "paper")
        ):
            result = "win"
            multiplier = 2.0
        else:
            result = "lose"
            multiplier = 0.0

        return {
            "user_pick": user_pick,
            "jakey_pick": jakey_pick,
            "user_emoji": emojis[user_pick],
            "jakey_emoji": emojis[jakey_pick],
            "result": result,
            "multiplier": multiplier
        }

    # ─── Instant: Blackjack Duel ──────────────────────────────────────────────

    def play_blackjack(self) -> dict:
        """Simulate a fast Blackjack hand against Jakey."""
        suits = ["♠️", "❤️", "♦️", "♣️"]
        ranks = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]

        def draw_card():
            return {"rank": random.choice(ranks), "suit": random.choice(suits)}

        def format_card(card):
            return f"{card['rank']}{card['suit']}"

        def format_hand(hand):
            return ", ".join(format_card(c) for c in hand)

        def get_hand_value(hand):
            value = 0
            aces = 0
            for card in hand:
                if card['rank'] in ('J', 'Q', 'K'):
                    value += 10
                elif card['rank'] == 'A':
                    value += 11
                    aces += 1
                else:
                    value += int(card['rank'])
            while value > 21 and aces:
                value -= 10
                aces -= 1
            return value

        player_hand = [draw_card(), draw_card()]
        dealer_hand = [draw_card(), draw_card()]

        player_actions = []
        dealer_actions = []

        # Player turn (Hit on < 17, Stand on 17+)
        while True:
            val = get_hand_value(player_hand)
            if val >= 17:
                break
            card = draw_card()
            player_hand.append(card)
            player_actions.append(f"HIT (drew {format_card(card)})")

        player_final = get_hand_value(player_hand)

        # Dealer turn (Hit on < 17, Stand on 17+)
        # Only plays if player didn't bust
        if player_final <= 21:
            while True:
                val = get_hand_value(dealer_hand)
                if val >= 17:
                    break
                card = draw_card()
                dealer_hand.append(card)
                dealer_actions.append(f"HIT (drew {format_card(card)})")

        dealer_final = get_hand_value(dealer_hand)

        # Determine winner
        is_blackjack = (len(player_hand) == 2 and player_final == 21)
        dealer_blackjack = (len(dealer_hand) == 2 and dealer_final == 21)

        if player_final > 21:
            result = "bust"
            multiplier = 0.0
        elif dealer_final > 21:
            result = "win"
            multiplier = 3.0 if is_blackjack else 2.0
        elif player_final > dealer_final:
            result = "win"
            multiplier = 3.0 if is_blackjack else 2.0
        elif player_final < dealer_final:
            result = "lose"
            multiplier = 0.0
        else:
            # push
            if is_blackjack and not dealer_blackjack:
                result = "win"
                multiplier = 3.0
            elif dealer_blackjack and not is_blackjack:
                result = "lose"
                multiplier = 0.0
            else:
                result = "push"
                multiplier = 0.5

        return {
            "player_initial": format_hand(player_hand[:2]),
            "dealer_initial": format_hand(dealer_hand[:2]),
            "player_hand": format_hand(player_hand),
            "dealer_hand": format_hand(dealer_hand),
            "player_val": player_final,
            "dealer_val": dealer_final,
            "player_actions": player_actions,
            "dealer_actions": dealer_actions,
            "result": result,
            "multiplier": multiplier,
            "blackjack": is_blackjack
        }

    # ─── Instant: Mines ───────────────────────────────────────────────────────

    def play_mines(self, mines_count: int, picks_list: list) -> dict:
        """Play Mines on a 3x3 grid with coordinates A1-C3."""
        mines_count = max(1, min(8, int(mines_count)))
        
        # Valid coordinates
        valid_cells = ["A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "C3"]
        
        # Normalize picks
        picks = []
        for p in picks_list:
            p_upper = p.strip().upper()
            if p_upper in valid_cells and p_upper not in picks:
                picks.append(p_upper)
                
        if not picks:
            return {"error": "No valid coordinates specified! Use A1-C3 (e.g., A1, B2)."}
            
        max_picks = 9 - mines_count
        if len(picks) > max_picks:
            picks = picks[:max_picks]
            
        # Select mine locations
        mine_locations = set(random.sample(valid_cells, mines_count))
        
        # Check if hit a mine
        hit_mine = None
        for p in picks:
            if p in mine_locations:
                hit_mine = p
                break
                
        if hit_mine:
            won = False
            multiplier = 0.0
        else:
            won = True
            # Compute math comb probability
            import math
            n = 9
            m = mines_count
            k = len(picks)
            prob = math.comb(n - m, k) / math.comb(n, k)
            multiplier = round(0.95 / prob, 2)
            
        # Generate grid visual representation
        # Rows: A, B, C. Cols: 1, 2, 3
        grid_lines = []
        grid_lines.append("   1️⃣  2️⃣  3️⃣")
        row_labels = {"A": "🇦", "B": "🇧", "C": "🇨"}
        
        for row in ["A", "B", "C"]:
            row_str = row_labels[row] + " "
            for col in ["1", "2", "3"]:
                cell = f"{row}{col}"
                if cell in picks:
                    if cell == hit_mine:
                        row_str += "💥 " # Hit mine!
                    else:
                        row_str += "💎 " # Safe pick!
                else:
                    if cell in mine_locations:
                        # Reveal mines at the end of the game
                        row_str += "💣 "
                    else:
                        row_str += "⬜ " # Safe but unpicked
            grid_lines.append(row_str)
            
        grid_visual = "\n".join(grid_lines)
        
        return {
            "mines_count": mines_count,
            "picks": picks,
            "mine_locations": list(mine_locations),
            "hit_mine": hit_mine,
            "won": won,
            "multiplier": multiplier,
            "grid_visual": grid_visual
        }
