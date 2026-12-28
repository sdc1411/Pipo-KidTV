from __future__ import annotations

import math
import random
import uuid
from typing import Any

from app.quiz.grades import grade_number, normalize_grade


def _make_unique_int_options(correct: int, candidates: list[int], rng: random.Random) -> tuple[list[str], int]:
    vals: list[int] = [correct]
    for c in candidates:
        if c != correct and c not in vals:
            vals.append(c)
        if len(vals) == 4:
            break
    step = 1
    while len(vals) < 4:
        cand = correct + step * rng.choice([-1, 1]) * rng.randint(1, 3)
        if cand not in vals:
            vals.append(cand)
        step += 1
    rng.shuffle(vals)
    return [str(v) for v in vals], vals.index(correct)


def _wrap(grade: str, topic: str, prompt: str, opts: list[str], idx: int, explain: str) -> dict[str, Any]:
    return {
        "id": f"gen_math_{uuid.uuid4().hex[:10]}",
        "subject_id": "math",
        "grade_group": grade,
        "topic": topic,
        "prompt": prompt,
        "options": opts,
        "answer_index": idx,
        "explain": explain,
        "tts_text": None,
        "source": "generator",
    }


def _gen_g1(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["add20", "sub20", "neighbor", "story"])
    if kind == "add20":
        a = rng.randint(2, 10)
        b = rng.randint(1, 10)
        ans = a + b
        opts, idx = _make_unique_int_options(ans, [ans + 1, ans - 1, ans + 2, max(0, ans - 2)], rng)
        return _wrap("Lớp 1", "Cộng phạm vi 20", f"Tính: {a} + {b} = ?", opts, idx, f"{a} cộng {b} bằng {ans}.")
    if kind == "sub20":
        b = rng.randint(1, 9)
        ans = rng.randint(1, 10)
        a = b + ans
        opts, idx = _make_unique_int_options(ans, [ans + 1, max(0, ans - 1), ans + 2, a], rng)
        return _wrap("Lớp 1", "Trừ phạm vi 20", f"Tính: {a} − {b} = ?", opts, idx, f"{a} trừ {b} bằng {ans}.")
    if kind == "neighbor":
        n = rng.randint(5, 19)
        if rng.random() < 0.5:
            ans = n + 1
            opts, idx = _make_unique_int_options(ans, [n - 1, n + 2, n], rng)
            return _wrap("Lớp 1", "Số liền sau", f"Số liền sau của {n} là số nào?", opts, idx, f"Số liền sau của {n} là {n} + 1 = {ans}.")
        ans = n - 1
        opts, idx = _make_unique_int_options(ans, [n + 1, n - 2, n], rng)
        return _wrap("Lớp 1", "Số liền trước", f"Số liền trước của {n} là số nào?", opts, idx, f"Số liền trước của {n} là {n} − 1 = {ans}.")
    a = rng.randint(3, 9)
    b = rng.randint(2, 6)
    ans = a + b
    opts, idx = _make_unique_int_options(ans, [ans + 1, ans - 1, a - 1], rng)
    return _wrap("Lớp 1", "Toán đố 1 bước", f"Lan có {a} quả táo, mẹ cho thêm {b} quả táo. Hỏi Lan có tất cả bao nhiêu quả táo?", opts, idx, f"Lan có {a} + {b} = {ans} quả táo.")


def _gen_g2(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["add100", "mul25", "find_x", "dm_cm"])
    if kind == "add100":
        a = rng.randint(18, 59)
        b = rng.randint(12, 38)
        ans = a + b
        opts, idx = _make_unique_int_options(ans, [ans + 10, ans - 10, ans + 1, ans - 1], rng)
        return _wrap("Lớp 2", "Cộng phạm vi 100", f"Tính: {a} + {b} = ?", opts, idx, f"{a} + {b} = {ans}.")
    if kind == "mul25":
        a = rng.choice([2, 3, 4, 5])
        b = rng.randint(2, 9)
        ans = a * b
        opts, idx = _make_unique_int_options(ans, [ans + a, max(1, ans - a), a + b, ans + 1], rng)
        return _wrap("Lớp 2", "Bảng nhân 2–5", f"Tính: {a} × {b} = ?", opts, idx, f"{a} × {b} = {ans}.")
    if kind == "find_x":
        x = rng.randint(10, 45)
        a = rng.randint(12, 35)
        b = x + a
        opts, idx = _make_unique_int_options(x, [x + 10, x - 1, x + 2, b], rng)
        return _wrap("Lớp 2", "Tìm x đơn giản", f"Tìm x biết: x + {a} = {b}", opts, idx, f"x = {b} − {a} = {x}.")
    dm = rng.randint(2, 9)
    cm = rng.randint(1, 9)
    ans = dm * 10 + cm
    opts, idx = _make_unique_int_options(ans, [dm + cm, ans + 10, ans - 10, dm * 100 + cm], rng)
    return _wrap("Lớp 2", "Đổi đơn vị dm–cm", f"Đổi đơn vị: {dm} dm {cm} cm = ... cm?", opts, idx, f"1 dm = 10 cm nên {dm} dm {cm} cm = {ans} cm.")


def _gen_g3(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["mul69", "div69", "expr", "unit", "sq_perim"])
    if kind == "mul69":
        a = rng.choice([6, 7, 8, 9])
        b = rng.randint(3, 9)
        ans = a * b
        opts, idx = _make_unique_int_options(ans, [ans + a, ans - a, ans + 2, ans - 1], rng)
        return _wrap("Lớp 3", "Bảng nhân 6–9", f"Tính: {a} × {b} = ?", opts, idx, f"{a} × {b} = {ans}.")
    if kind == "div69":
        b = rng.choice([6, 7, 8, 9])
        ans = rng.randint(3, 9)
        a = b * ans
        opts, idx = _make_unique_int_options(ans, [ans + 1, ans - 1, ans + 2, b], rng)
        return _wrap("Lớp 3", "Bảng chia 6–9", f"Tính: {a} : {b} = ?", opts, idx, f"{a} : {b} = {ans}.")
    if kind == "expr":
        a = rng.randint(15, 45)
        b = rng.randint(3, 8)
        c = rng.randint(2, 7)
        ans = a + b * c
        opts, idx = _make_unique_int_options(ans, [(a + b) * c, ans + 10, ans - 5, ans + b], rng)
        return _wrap("Lớp 3", "Thứ tự phép tính", f"Tính giá trị biểu thức: {a} + {b} × {c} = ?", opts, idx, f"Nhân trước, cộng sau: {b} × {c} = {b * c}; {a} + {b * c} = {ans}.")
    if kind == "unit":
        h = rng.randint(1, 4)
        m = rng.choice([10, 15, 20, 30, 45])
        ans = h * 60 + m
        opts, idx = _make_unique_int_options(ans, [h * 100 + m, ans + 10, ans - 10, ans + 60], rng)
        return _wrap("Lớp 3", "Đổi đơn vị giờ–phút", f"Đổi đơn vị: {h} giờ {m} phút = ... phút?", opts, idx, f"1 giờ = 60 phút nên {h} giờ {m} phút = {ans} phút.")
    side = rng.randint(5, 20)
    ans = side * 4
    opts, idx = _make_unique_int_options(ans, [side * side, side * 2, ans + 4, ans - 4], rng)
    return _wrap("Lớp 3", "Chu vi hình vuông", f"Hình vuông có cạnh {side} cm. Chu vi hình vuông là bao nhiêu cm?", opts, idx, f"Chu vi hình vuông = {side} × 4 = {ans} cm.")


def _gen_g4(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["paren_expr", "avg", "sum_diff", "rect_area"])
    if kind == "paren_expr":
        a = rng.randint(12, 48)
        b = rng.randint(8, 32)
        c = rng.randint(2, 6)
        d = rng.randint(5, 25)
        ans = (a + b) * c - d
        opts, idx = _make_unique_int_options(ans, [ans + 10, ans - 10, a + b * c - d, ans + c], rng)
        return _wrap("Lớp 4", "Thứ tự phép tính", f"Tính giá trị biểu thức: ({a} + {b}) × {c} − {d} = ?", opts, idx, f"({a}+{b})={a+b}; ×{c}={(a+b)*c}; −{d}={ans}.")
    if kind == "avg":
        avg = rng.randint(12, 35)
        d1 = rng.randint(2, 8)
        a, b, c = avg - d1, avg, avg + d1
        opts, idx = _make_unique_int_options(avg, [avg + 2, avg - 2, a + b + c, avg + d1], rng)
        return _wrap("Lớp 4", "Trung bình cộng", f"Tìm số trung bình cộng của {a}, {b} và {c}:", opts, idx, f"({a} + {b} + {c}) : 3 = {avg}.")
    if kind == "sum_diff":
        big = rng.randint(25, 55)
        small = rng.randint(8, big - 6)
        s = big + small
        diff = big - small
        opts, idx = _make_unique_int_options(big, [small, s // 2, big + 2, big - 2], rng)
        return _wrap("Lớp 4", "Tổng và Hiệu", f"Tổng hai số là {s}, hiệu hai số là {diff}. Số lớn là bao nhiêu?", opts, idx, f"Số lớn = ({s} + {diff}) : 2 = {big}.")
    w = rng.randint(6, 18)
    length = w + rng.randint(3, 12)
    ans = length * w
    opts, idx = _make_unique_int_options(ans, [(length + w) * 2, ans + w, ans - w, ans + 10], rng)
    return _wrap("Lớp 4", "Diện tích hình chữ nhật", f"Hình chữ nhật dài {length} cm, rộng {w} cm. Diện tích là bao nhiêu cm²?", opts, idx, f"Diện tích = {length} × {w} = {ans} cm².")


def _gen_g5(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["percent", "distance", "tri_area", "decimal"])
    if kind == "percent":
        pct = rng.choice([10, 20, 25, 50, 75])
        base = rng.choice([40, 60, 80, 120, 200])
        ans = (base * pct) // 100
        opts, idx = _make_unique_int_options(ans, [ans + 5, max(1, ans - 5), ans * 2, base // 10], rng)
        return _wrap("Lớp 5", "Tỉ số phần trăm", f"{pct}% của {base} là bao nhiêu?", opts, idx, f"{pct}% của {base} = {base} × {pct} : 100 = {ans}.")
    if kind == "distance":
        v = rng.choice([30, 40, 45, 50, 60])
        t = rng.randint(2, 5)
        ans = v * t
        opts, idx = _make_unique_int_options(ans, [v + t, ans + v, ans - 10, ans + 20], rng)
        return _wrap("Lớp 5", "Toán chuyển động", f"Ô tô đi với vận tốc {v} km/giờ trong {t} giờ. Quãng đường đi được là (km):", opts, idx, f"s = v × t = {v} × {t} = {ans} km.")
    if kind == "tri_area":
        base = rng.choice([6, 8, 10, 12, 14, 16])
        h = rng.randint(4, 12)
        ans = (base * h) // 2
        opts, idx = _make_unique_int_options(ans, [base * h, ans + base, max(1, ans - h), ans + 4], rng)
        return _wrap("Lớp 5", "Diện tích tam giác", f"Tam giác có đáy {base} cm, chiều cao {h} cm. Diện tích là bao nhiêu cm²?", opts, idx, f"S = ({base} × {h}) : 2 = {ans} cm².")
    a = rng.randint(12, 48)
    b = rng.randint(11, 39)
    ans_f = round(a / 10 + b / 10, 1)
    correct_s = f"{ans_f:.1f}".replace(".", ",")
    wrongs = [
        f"{ans_f + 0.1:.1f}".replace(".", ","),
        f"{ans_f - 0.1:.1f}".replace(".", ","),
        f"{ans_f + 1.0:.1f}".replace(".", ","),
        f"{ans_f + 0.5:.1f}".replace(".", ","),
    ]
    opts = [correct_s]
    for w in wrongs:
        if w != correct_s and w not in opts:
            opts.append(w)
        if len(opts) == 4:
            break
    rng.shuffle(opts)
    return _wrap("Lớp 5", "Số thập phân", f"Tính: {a/10:.1f}".replace(".", ",") + f" + {b/10:.1f}".replace(".", ",") + " = ?", opts, opts.index(correct_s), f"Cộng phần nguyên và thập phân được {correct_s}.")


def _gen_g6(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["int_ops", "power", "gcd", "find_x_int"])
    if kind == "int_ops":
        a = rng.randint(-15, 10)
        b = rng.randint(-12, 15)
        ans = a + b
        b_str = f"({b})" if b < 0 else str(b)
        opts, idx = _make_unique_int_options(ans, [-ans, ans + 2, ans - 2, a - b], rng)
        return _wrap("Lớp 6", "Số nguyên", f"Tính: ({a}) + {b_str} = ?", opts, idx, f"Kết quả là {ans}.")
    if kind == "power":
        base = rng.choice([2, 3, 4, 5])
        exp = 3 if base <= 3 else 2
        ans = base ** exp
        opts, idx = _make_unique_int_options(ans, [base * exp, ans + base, ans - 1, ans + 2], rng)
        return _wrap("Lớp 6", "Lũy thừa", f"Giá trị của {base}^{exp} là:", opts, idx, f"{base}^{exp} = {ans}.")
    if kind == "gcd":
        g = rng.choice([2, 3, 4, 5, 6])
        m1 = rng.choice([2, 3, 5])
        m2 = rng.choice([4, 7])
        a, b = g * m1, g * m2
        ans = math.gcd(a, b)
        opts, idx = _make_unique_int_options(ans, [ans * 2, max(1, ans - 1), ans + 1, min(a, b)], rng)
        return _wrap("Lớp 6", "ƯCLN", f"Ước chung lớn nhất (ƯCLN) của {a} và {b} là:", opts, idx, f"ƯCLN({a}, {b}) = {ans}.")
    x = rng.randint(-10, 12)
    a = rng.randint(3, 14)
    b = x + a
    opts, idx = _make_unique_int_options(x, [-x, x + 2, x - 2, b + a], rng)
    return _wrap("Lớp 6", "Tìm x nguyên", f"Tìm số nguyên x biết: x + {a} = {b}", opts, idx, f"x = {b} − {a} = {x}.")


def _gen_g7(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["abs_val", "tri_angle", "alg_expr", "proportion"])
    if kind == "abs_val":
        a = rng.randint(-20, -3)
        b = rng.randint(2, 12)
        ans = abs(a) + b
        opts, idx = _make_unique_int_options(ans, [a + b, abs(a) - b, ans + 2, ans - 1], rng)
        return _wrap("Lớp 7", "Giá trị tuyệt đối", f"Tính giá trị biểu thức: |{a}| + {b} = ?", opts, idx, f"|{a}| = {abs(a)}; {abs(a)} + {b} = {ans}.")
    if kind == "tri_angle":
        a1 = rng.randint(35, 75)
        a2 = rng.randint(30, 70)
        ans = 180 - a1 - a2
        opts, idx = _make_unique_int_options(ans, [ans + 10, max(10, ans - 10), a1 + a2, 90 - min(a1, 80)], rng)
        return _wrap("Lớp 7", "Tổng ba góc tam giác", f"Tam giác có hai góc là {a1}° và {a2}°. Góc còn lại bằng bao nhiêu độ?", opts, idx, f"180° − ({a1}° + {a2}°) = {ans}°.")
    if kind == "alg_expr":
        x = rng.randint(-4, 6)
        a = rng.randint(2, 5)
        b = rng.randint(-7, 7)
        ans = a * x + b
        b_str = f"+ {b}" if b >= 0 else f"− {abs(b)}"
        opts, idx = _make_unique_int_options(ans, [-ans, ans + a, ans - 2, a * x - b], rng)
        return _wrap("Lớp 7", "Biểu thức đại số", f"Tính giá trị biểu thức {a}x {b_str} tại x = {x}:", opts, idx, f"{a}·({x}) {b_str} = {ans}.")
    k = rng.randint(2, 6)
    a = rng.randint(2, 7)
    x = a * k
    opts, idx = _make_unique_int_options(x, [x + k, max(1, x - k), x + a, a + k], rng)
    return _wrap("Lớp 7", "Tỉ lệ thức", f"Tìm x biết: x : {k} = {a} : 1", opts, idx, f"x = {a} × {k} = {x}.")


def _gen_g8(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["linear_eq", "identity_sq", "identity_diff", "pythagore", "linear_func"])
    if kind == "linear_eq":
        x = rng.randint(-6, 15)
        a = rng.randint(3, 8)
        c = rng.randint(1, a - 1)
        b = rng.randint(-12, 12)
        d = (a - c) * x + b
        b_str = f"+ {b}" if b >= 0 else f"− {abs(b)}"
        d_str = f"+ {d}" if d >= 0 else f"− {abs(d)}"
        opts, idx = _make_unique_int_options(x, [-x, x + 2, x - 2, x + 1], rng)
        return _wrap("Lớp 8", "Phương trình bậc nhất", f"Giải phương trình: {a}x {b_str} = {c}x {d_str}. Giá trị của x là:", opts, idx, f"({a}−{c})x = {d - b} ⇒ x = {x}.")
    if kind == "identity_sq":
        a = rng.randint(2, 9)
        b = rng.randint(2, 7)
        op = rng.choice(["+", "-"])
        ans = (a + b) ** 2 if op == "+" else (a - b) ** 2
        opts, idx = _make_unique_int_options(ans, [a * a + b * b, (a + b) ** 2 if op == "-" else (a - b) ** 2, ans + 4, ans - 2], rng)
        return _wrap("Lớp 8", "Hằng đẳng thức", f"Tính nhanh: {a}² {'+' if op == '+' else '−'} 2·{a}·{b} + {b}² = ?", opts, idx, f"({a} {op} {b})² = {ans}.")
    if kind == "identity_diff":
        a = rng.randint(11, 29)
        b = rng.randint(1, 9)
        ans = a * a - b * b
        opts, idx = _make_unique_int_options(ans, [(a - b) ** 2, ans + 10, ans - 10, ans + 2 * b], rng)
        return _wrap("Lớp 8", "Hằng đẳng thức", f"Tính nhanh: {a}² − {b}² = ?", opts, idx, f"({a}−{b})({a}+{b}) = {ans}.")
    if kind == "pythagore":
        base = rng.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17)])
        k = rng.randint(1, 3)
        a, b, c = base[0] * k, base[1] * k, base[2] * k
        opts, idx = _make_unique_int_options(c, [a + b, c + 2, c - 1, c + 1], rng)
        return _wrap("Lớp 8", "Định lý Pythagore", f"Tam giác vuông có hai cạnh góc vuông {a} cm và {b} cm. Cạnh huyền dài (cm):", opts, idx, f"√({a}² + {b}²) = {c} cm.")
    a = rng.choice([-4, -3, -2, 2, 3, 4, 5])
    b = rng.randint(-9, 9)
    x = rng.randint(-5, 6)
    ans = a * x + b
    b_str = f"+ {b}" if b >= 0 else f"− {abs(b)}"
    opts, idx = _make_unique_int_options(ans, [a * x - b, -ans, ans + a, ans - a], rng)
    return _wrap("Lớp 8", "Hàm số bậc nhất", f"Cho hàm số y = {a}x {b_str}. Giá trị của y tại x = {x} là:", opts, idx, f"y = {a}·({x}) {b_str} = {ans}.")


def _gen_g9(rng: random.Random) -> dict[str, Any]:
    kind = rng.choice(["sqrt", "sys_eq", "viete", "trig"])
    if kind == "sqrt":
        a = rng.randint(3, 15)
        b = rng.randint(2, 10)
        ans = a + b
        opts, idx = _make_unique_int_options(ans, [a * a + b * b, ans + 2, abs(a - b), ans - 1], rng)
        return _wrap("Lớp 9", "Căn bậc hai", f"Tính giá trị biểu thức: √{a*a} + √{b*b} = ?", opts, idx, f"√{a*a} + √{b*b} = {a} + {b} = {ans}.")
    if kind == "sys_eq":
        x = rng.randint(3, 14)
        y = rng.randint(1, x - 1)
        opts, idx = _make_unique_int_options(x, [y, x + y, x + 2, max(1, x - 1)], rng)
        return _wrap("Lớp 9", "Hệ phương trình", f"Cho hệ: x + y = {x + y} và x − y = {x - y}. Giá trị của x là:", opts, idx, f"Cộng hai phương trình: 2x = {2*x} ⇒ x = {x}.")
    if kind == "viete":
        r1 = rng.randint(1, 7)
        r2 = rng.randint(1, 7)
        b = -(r1 + r2)
        c = r1 * r2
        ans = r1 + r2
        opts, idx = _make_unique_int_options(ans, [-ans, c, ans + 1, ans - 1], rng)
        return _wrap("Lớp 9", "Hệ thức Vi-ét", f"Phương trình x² − {ans}x + {c} = 0 có tổng hai nghiệm x₁ + x₂ bằng:", opts, idx, f"Theo hệ thức Vi-ét: x₁ + x₂ = −b/a = {ans} (với b = {b}).")
    trig_bank = [
        ("sin 30°", "1/2", ["√3/2", "√2/2", "1"]),
        ("cos 60°", "1/2", ["√3/2", "√2/2", "0"]),
        ("tan 45°", "1", ["√3", "1/2", "√2/2"]),
        ("sin 90°", "1", ["0", "1/2", "√3/2"]),
    ]
    expr, correct_s, wrongs = rng.choice(trig_bank)
    opts = [correct_s, *wrongs]
    rng.shuffle(opts)
    return _wrap("Lớp 9", "Tỉ số lượng giác", f"Giá trị của {expr} bằng:", opts, opts.index(correct_s), f"Theo bảng giá trị lượng giác góc đặc biệt: {expr} = {correct_s}.")


_GENERATORS = {
    1: _gen_g1,
    2: _gen_g2,
    3: _gen_g3,
    4: _gen_g4,
    5: _gen_g5,
    6: _gen_g6,
    7: _gen_g7,
    8: _gen_g8,
    9: _gen_g9,
}


def generate_math_question(grade_group: str = "Lớp 4", rng: random.Random | None = None) -> dict[str, Any]:
    """Generate a valid Math question tailored exactly to 'Lớp 1' .. 'Lớp 9'."""
    r = rng if rng is not None else random.Random()
    norm = normalize_grade(grade_group)
    num = grade_number(norm) or 4
    fn = _GENERATORS.get(num, _gen_g4)
    return fn(r)
