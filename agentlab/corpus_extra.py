"""Extra hand-written corpus tasks (I-86): 12 dev and 60 test tasks with fixed ground truth."""
from __future__ import annotations

from .corpus import BenchmarkTask, _code, _multi, _single


def _structured(task_id: str, split: str, category: str, goal: str, expected: str) -> BenchmarkTask:
    return BenchmarkTask(id=task_id, category=category, split=split, goal=goal,
                         grading="scalar", expected=expected)


DEV_EXTRA: list[BenchmarkTask] = [
    # 4 multi-part
    _multi("D-XM1", "dev", [
        "Convert: 2.5 km to m.",
        "Percent: 15% of 200.",
    ], ["2500 m", "30"]),
    _multi("D-XM2", "dev", [
        "Date: Days between 2026-01-01 and 2026-02-01.",
        "Calculate: 12 * 4 + 3.",
    ], ["31", "51"]),
    _multi("D-XM3", "dev", [
        "Convert: 3 kg to g.",
        "Date: Add 10 days to 2026-01-01.",
        "Discount: price 120 with discount 25%.",
    ], ["3000 g", "2026-01-11", "90"]),
    _multi("D-XM4", "dev", [
        "Percent: 12.5% of 80.",
        "Logic: Next number in the sequence: 1, 3, 5, 7.",
        'Analyze the text: "One two three."',
    ], ["10", "9", "word_count=3; sentence_count=1; longest_word=three"]),
    # 2 units, 2 datetime, 2 percent
    _structured("D-SU1", "dev", "units", "Convert: 2 km to m.", "2000 m"),
    _structured("D-SU2", "dev", "units", "Convert: 4 kg to g.", "4000 g"),
    _structured("D-SD1", "dev", "datetime",
                "Date: Days between 2026-01-01 and 2026-01-11.", "10"),
    _structured("D-SD2", "dev", "datetime",
                "Date: Add 3 days to 2026-01-01.", "2026-01-04"),
    _structured("D-SP1", "dev", "percent", "Percent: 10% of 50.", "5"),
    _structured("D-SP2", "dev", "percent",
                "Discount: price 100 with discount 20%.", "80"),
    # 2 code
    _code("D-XC1", "dev", """
Write a Python function `def slugify(text):` that converts text to a lowercase ASCII slug: keep letters and digits, replace each run of other characters with one hyphen, and remove leading or trailing hyphens.
Checks:
- slugify("Dev Test") == "dev-test"
- slugify("Hello_World!") == "hello-world"
- slugify("  X  ") == "x"
""", ['slugify("Dev Test") == "dev-test"', 'slugify("Hello_World!") == "hello-world"',
      'slugify("  X  ") == "x"']),
    _code("D-XC2", "dev", """
Write a Python function `def count_words(text):` that returns a dictionary mapping each lowercase word to its count. A word is a maximal run of letters and digits; ignore punctuation and case.
Checks:
- count_words("a a") == {"a": 2}
- count_words("One, two, one!") == {"one": 2, "two": 1}
- count_words("x y") == {"x": 1, "y": 1}
""", ['count_words("a a") == {"a": 2}',
      'count_words("One, two, one!") == {"one": 2, "two": 1}',
      'count_words("x y") == {"x": 1, "y": 1}']),
]

TEST_EXTRA: list[BenchmarkTask] = [
    # ------------------------------------------------------- 18 multi-part test
    _multi("T-XM1", "test", [
        "Convert: 1500 m to km.",
        "Percent: 25% of 80.",
    ], ["1.5 km", "20"]),
    _multi("T-XM2", "test", [
        "Date: Days between 2026-01-01 and 2026-03-01.",
        "Calculate: (14 - 6) * 7.",
    ], ["59", "56"]),
    _multi("T-XM3", "test", [
        "Convert: 2 h to min.",
        "Date: Add 30 days to 2026-04-15.",
        "Discount: price 80 with discount 10%.",
    ], ["120 min", "2026-05-15", "72"]),
    _multi("T-XM4", "test", [
        "Percent: 75% of 240.",
        "Logic: Evaluate the boolean expression: NOT (A AND B) with A=true, B=true.",
    ], ["180", "false"]),
    _multi("T-XM5", "test", [
        "Convert: 2500 g to kg.",
        "Date: Weekday of 2026-01-01.",
        'Transform the text: "AgentLab ROCKS" Operation: lower.',
    ], ["2.5 kg", "Thursday", "agentlab rocks"]),
    _multi("T-XM6", "test", [
        "Interest: principal 1000 at 5% for 3 years (simple).",
        "Calculate: 9 * 9 - 4.",
        'Analyze the text: "Check. Improve. Ship."',
    ], ["150", "77", "word_count=3; sentence_count=3; longest_word=Improve"]),
    _multi("T-XM7", "test", [
        "Convert: 90 min to h.",
        "Percent: 8% of 50.",
        "Date: Days between 2025-12-31 and 2026-01-01.",
    ], ["1.5 h", "4", "1"]),
    _multi("T-XM8", "test", [
        "Discount: price 250 with discount 20%.",
        "Data: 2, 4, 6, 8. Compute: mean, range.",
        "Date: Add 1 day to 2024-02-28.",
    ], ["200", "mean=5; range=6", "2024-02-29"]),
    _multi("T-XM9", "test", [
        "Convert: 5000 mm to m.",
        "Interest: principal 2500 at 4% for 2 years (simple).",
        'Transform the text: "delta alpha charlie" Operation: sort_words.',
    ], ["5 m", "200", "alpha charlie delta"]),
    _multi("T-XM10", "test", [
        "Date: Weekday of 2026-12-25.",
        "Calculate: 100 - 17 * 3.",
        "Percent: 30% of 90.",
    ], ["Friday", "49", "27"]),
    _multi("T-XM11", "test", [
        "Convert: 7.5 l to ml.",
        'Analyze the text: "Plan. Verify. Integrate."',
    ], ["7500 ml", "word_count=3; sentence_count=3; longest_word=Integrate"]),
    _multi("T-XM12", "test", [
        "Date: Days between 2024-02-28 and 2024-03-01.",
        "Convert: 400 mg to g.",
        "Percent: 6% of 450.",
    ], ["2", "0.4 g", "27"]),
    _multi("T-XM13", "test", [
        "Logic: Next number in the sequence: 2, 5, 8, 11.",
        "Date: Add 10 days to 2026-01-01.",
        "Discount: price 200 with discount 15%.",
    ], ["14", "2026-01-11", "170"]),
    _multi("T-XM14", "test", [
        "Data: 10, 20, 30. Compute: total, mean, max.",
        "Convert: 45 s to min.",
    ], ["total=60; mean=20; max=30", "0.75 min"]),
    _multi("T-XM15", "test", [
        "Percent: 12.5% of 80.",
        "Date: Weekday of 2024-02-29.",
        "Calculate: 6 ** 3 - 16 / 4.",
    ], ["10", "Thursday", "212"]),
    _multi("T-XM16", "test", [
        "Convert: 0.25 km to cm.",
        "Logic: Evaluate the boolean expression: (A OR B) AND C with A=false, B=true, C=false.",
        'Transform the text: "one two three" Operation: reverse_words.',
    ], ["25000 cm", "false", "three two one"]),
    _multi("T-XM17", "test", [
        "Date: Days between 2026-01-01 and 2026-12-31.",
        "Interest: principal 800 at 2.5% for 4 years (simple).",
        "Convert: 1200 s to min.",
    ], ["364", "80", "20 min"]),
    _multi("T-XM18", "test", [
        "Percent: 20% of 150.",
        'Analyze the text: "Small progress. Big wins."',
        "Date: Add 5 days to 2026-12-28.",
    ], ["30", "word_count=4; sentence_count=2; longest_word=progress",
        "2027-01-02"]),
    # --------------------------------------------------- 6 units test tasks
    _structured("T-XU1", "test", "units", "Convert: 1500 m to km.", "1.5 km"),
    _structured("T-XU2", "test", "units", "Convert: 3 kg to g.", "3000 g"),
    _structured("T-XU3", "test", "units", "Convert: 2 h to min.", "120 min"),
    _structured("T-XU4", "test", "units", "Convert: 2500 g to kg.", "2.5 kg"),
    _structured("T-XU5", "test", "units", "Convert: 5000 mm to m.", "5 m"),
    _structured("T-XU6", "test", "units", "Convert: 7.5 l to ml.", "7500 ml"),
    # ------------------------------------------------- 6 datetime test tasks
    _structured("T-XD1", "test", "datetime",
                "Date: Days between 2026-01-01 and 2026-02-01.", "31"),
    _structured("T-XD2", "test", "datetime",
                "Date: Add 10 days to 2026-01-01.", "2026-01-11"),
    _structured("T-XD3", "test", "datetime",
                "Date: Weekday of 2026-01-01.", "Thursday"),
    _structured("T-XD4", "test", "datetime",
                "Date: Days between 2024-02-28 and 2024-03-01.", "2"),
    _structured("T-XD5", "test", "datetime",
                "Date: Add 1 day to 2024-02-28.", "2024-02-29"),
    _structured("T-XD6", "test", "datetime",
                "Date: Weekday of 2026-07-04.", "Saturday"),
    # -------------------------------------------------- 6 percent test tasks
    _structured("T-XP1", "test", "percent", "Percent: 15% of 200.", "30"),
    _structured("T-XP2", "test", "percent", "Percent: 12.5% of 80.", "10"),
    _structured("T-XP3", "test", "percent", "Percent: 75% of 240.", "180"),
    _structured("T-XP4", "test", "percent",
                "Discount: price 120 with discount 25%.", "90"),
    _structured("T-XP5", "test", "percent",
                "Interest: principal 1000 at 5% for 3 years (simple).", "150"),
    _structured("T-XP6", "test", "percent",
                "Discount: price 80 with discount 10%.", "72"),
    # ------------------------------------------- 12 existing-kind test tasks
    _single("T-XS1", "test", "What is (5 + 7) * 3?", "36"),
    _single("T-XS2", "test", "What is 144 / 12 + 8?", "20"),
    _single("T-XS3", "test", "What is 2 ** 7 - 30?", "98"),
    _single("T-XS4", "test", "What is 19 % 5 + 6 * 4?", "28"),
    _single("T-XS5", "test", 'Analyze the text: "Agents learn fast."',
            "word_count=3; sentence_count=1; longest_word=Agents"),
    _single("T-XS6", "test", 'Analyze the text: "Plan. Check. Ship."',
            "word_count=3; sentence_count=3; longest_word=Check"),
    _single("T-XS7", "test",
            'Transform the text: "One Two Three" Operation: lower.', "one two three"),
    _single("T-XS8", "test",
            'Transform the text: "c b a" Operation: sort_words.', "a b c"),
    _single("T-XS9", "test", "Data: 2, 4, 6, 8. Compute: mean, range.",
            "mean=5; range=6"),
    _single("T-XS10", "test", "Data: 10, 20, 30. Compute: total, max.",
            "total=60; max=30"),
    _single("T-XS11", "test", "Next number in the sequence: 2, 5, 8, 11.", "14"),
    _single("T-XS12", "test",
            "Evaluate the boolean expression: NOT A OR B with A=false, B=false.", "true"),
    # ---------------------------------------------------- 12 code test tasks
    _code("T-XC1", "test", """
Write a Python function `def slugify(text):` that converts text to a lowercase ASCII slug: keep letters and digits, replace each run of other characters with one hyphen, and remove leading or trailing hyphens.
Checks:
- slugify("Agent Lab") == "agent-lab"
- slugify("Hello, World!") == "hello-world"
- slugify("A  B") == "a-b"
""", ['slugify("Agent Lab") == "agent-lab"',
      'slugify("Hello, World!") == "hello-world"', 'slugify("A  B") == "a-b"']),
    _code("T-XC2", "test", """
Write a Python function `def slugify(text):` that converts text to a lowercase ASCII slug: keep letters and digits, replace each run of other characters with one hyphen, and remove leading or trailing hyphens.
Checks:
- slugify("X") == "x"
- slugify("  Trim Me  ") == "trim-me"
- slugify("a--b") == "a-b"
""", ['slugify("X") == "x"', 'slugify("  Trim Me  ") == "trim-me"',
      'slugify("a--b") == "a-b"']),
    _code("T-XC3", "test", """
Write a Python function `def slugify(text):` that converts text to a lowercase ASCII slug: keep letters and digits, replace each run of other characters with one hyphen, and remove leading or trailing hyphens.
Checks:
- slugify("C++ Guide") == "c-guide"
- slugify("2026!") == "2026"
- slugify("Ä") == ""
""", ['slugify("C++ Guide") == "c-guide"', 'slugify("2026!") == "2026"',
      'slugify("Ä") == ""']),
    _code("T-XC4", "test", """
Write a Python function `def fibonacci(n):` that returns the n-th Fibonacci number with fibonacci(0) == 0 and fibonacci(1) == 1.
Checks:
- fibonacci(4) == 3
- fibonacci(7) == 13
- fibonacci(12) == 144
""", ["fibonacci(4) == 3", "fibonacci(7) == 13", "fibonacci(12) == 144"]),
    _code("T-XC5", "test", """
Write a Python function `def fibonacci(n):` that returns the n-th Fibonacci number with fibonacci(0) == 0 and fibonacci(1) == 1.
Checks:
- fibonacci(5) == 5
- fibonacci(8) == 21
- fibonacci(11) == 89
""", ["fibonacci(5) == 5", "fibonacci(8) == 21", "fibonacci(11) == 89"]),
    _code("T-XC6", "test", """
Write a Python function `def fibonacci(n):` that returns the n-th Fibonacci number with fibonacci(0) == 0 and fibonacci(1) == 1.
Checks:
- fibonacci(6) == 8
- fibonacci(9) == 34
- fibonacci(13) == 233
""", ["fibonacci(6) == 8", "fibonacci(9) == 34", "fibonacci(13) == 233"]),
    _code("T-XC7", "test", """
Write a Python function `def is_palindrome(text):` that returns True when text is a palindrome after ignoring case and non-alphanumeric characters; otherwise False.
Checks:
- is_palindrome("Racecar") == True
- is_palindrome("hello") == False
- is_palindrome("Was it a car or a cat I saw?") == True
""", ['is_palindrome("Racecar") == True', 'is_palindrome("hello") == False',
      'is_palindrome("Was it a car or a cat I saw?") == True']),
    _code("T-XC8", "test", """
Write a Python function `def is_palindrome(text):` that returns True when text is a palindrome after ignoring case and non-alphanumeric characters; otherwise False.
Checks:
- is_palindrome("12321") == True
- is_palindrome("ab") == False
- is_palindrome("A") == True
""", ['is_palindrome("12321") == True', 'is_palindrome("ab") == False',
      'is_palindrome("A") == True']),
    _code("T-XC9", "test", """
Write a Python function `def is_palindrome(text):` that returns True when text is a palindrome after ignoring case and non-alphanumeric characters; otherwise False.
Checks:
- is_palindrome("No lemon, no melon") == True
- is_palindrome("abc") == False
- is_palindrome("!!") == True
""", ['is_palindrome("No lemon, no melon") == True', 'is_palindrome("abc") == False',
      'is_palindrome("!!") == True']),
    _code("T-XC10", "test", """
Write a Python function `def count_words(text):` that returns a dictionary mapping each lowercase word to its count. A word is a maximal run of letters and digits; ignore punctuation and case.
Checks:
- count_words("red blue red") == {"red": 2, "blue": 1}
- count_words("Test test TEST") == {"test": 3}
- count_words("A1 b2 a1") == {"a1": 2, "b2": 1}
""", ['count_words("red blue red") == {"red": 2, "blue": 1}',
      'count_words("Test test TEST") == {"test": 3}',
      'count_words("A1 b2 a1") == {"a1": 2, "b2": 1}']),
    _code("T-XC11", "test", """
Write a Python function `def count_words(text):` that returns a dictionary mapping each lowercase word to its count. A word is a maximal run of letters and digits; ignore punctuation and case.
Checks:
- count_words("one") == {"one": 1}
- count_words("Two, two!") == {"two": 2}
- count_words(" ") == {}
""", ['count_words("one") == {"one": 1}', 'count_words("Two, two!") == {"two": 2}',
      'count_words(" ") == {}']),
    _code("T-XC12", "test", """
Write a Python function `def count_words(text):` that returns a dictionary mapping each lowercase word to its count. A word is a maximal run of letters and digits; ignore punctuation and case.
Checks:
- count_words("Agent agent AGENT") == {"agent": 3}
- count_words("x y x") == {"x": 2, "y": 1}
- count_words("go, go, stop") == {"go": 2, "stop": 1}
""", ['count_words("Agent agent AGENT") == {"agent": 3}',
      'count_words("x y x") == {"x": 2, "y": 1}',
      'count_words("go, go, stop") == {"go": 2, "stop": 1}']),
]

EXTRA_CORPUS: list[BenchmarkTask] = DEV_EXTRA + TEST_EXTRA
