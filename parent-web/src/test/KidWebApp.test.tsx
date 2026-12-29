import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AlertProvider } from "../contexts/AlertContext";
import { KidWebApp } from "../kid/KidWebApp";

describe("KidWebApp (/kid for iPhone/iPad)", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/kid?code=482913");
    vi.restoreAllMocks();
  });

  it("pairs with 6-digit code, solves quiz with wrong+makeup (+5/-1/+2), and redeems a reward", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const json = (data: unknown, status = 200) =>
        new Response(JSON.stringify(data), {
          status,
          headers: { "Content-Type": "application/json" },
        });

      if (url.includes("/api/tv/pair")) {
        return json({
          ok: true,
          device_id: "dev_ipad",
          device_name: "iPad Bé Na",
          device_type: "tablet",
          device_token: "kid-tok-12345678",
        });
      }
      if (url.includes("/api/tv/bootstrap")) {
        return json({
          server_time: "2026-12-29T17:30:00",
          profiles: [
            {
              id: "na",
              name: "Bé Na",
              grade: "Lớp 4",
              avatar: "👧",
              avatar_url: "",
              color: "#E41E66",
              bg_soft: "#FCE7F3",
              stars: 60,
              streak: 3,
              questions_to_unlock: 2,
              wrong_lock_sec: 1,
              today_used_min: 10,
              today_limit_min: 60,
              today_remaining_min: 50,
            },
          ],
          subjects: [{ id: "math", name: "Toán", icon: "🔢", color: "#E41E66", bg: "#FCE7F3", tts_enabled: false }],
          rewards: [
            {
              id: "rw_cream",
              title: "1 cây kem mát lạnh",
              icon: "🍦",
              description: "Quà ngoài đời",
              star_cost: 40,
              reward_type: "physical",
              minutes_value: 0,
              child_id: "",
              enabled: true,
              sort_order: 0,
            },
          ],
          recent_redemptions: [],
        });
      }
      if (url.includes("/api/tv/quiz/start")) {
        return json({
          child_id: "na",
          questions: [
            {
              id: "q1",
              subject_id: "math",
              grade_group: "Lớp 4",
              topic: "Cộng",
              prompt: "1 + 1 = ?",
              options: ["2", "3"],
              answer_index: 0,
              explain: "1 + 1 = 2",
              tts_text: null,
              image_url: null,
            },
            {
              id: "q2",
              subject_id: "math",
              grade_group: "Lớp 4",
              topic: "Cộng",
              prompt: "2 + 2 = ?",
              options: ["3", "4"],
              answer_index: 1,
              explain: "2 + 2 = 4",
              tts_text: null,
              image_url: null,
            },
          ],
        });
      }
      if (url.includes("/api/tv/quiz/complete")) {
        const body = JSON.parse(String(init?.body));
        expect(body.grant_session).toBe(false);
        return json({
          primary_correct: 1,
          makeup_correct: 1,
          wrong_count: 1,
          stars_earned: 6,
          total_stars: 66,
        });
      }
      if (url.includes("/api/tv/rewards/redeem")) {
        return json({
          ok: true,
          reward_title: "1 cây kem mát lạnh",
          reward_type: "physical",
          minutes_value: 0,
          remaining_stars: 26,
        });
      }
      return json({ ok: true });
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(
      <AlertProvider>
        <KidWebApp />
      </AlertProvider>,
    );

    // Pre-filled from ?code=482913
    expect(screen.getByDisplayValue("482913")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Kết nối & Bắt đầu học/ }));

    expect(await screen.findByText(/Ví sao của Bé Na/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Bắt đầu làm 2 câu/ }));

    // Q1 wrong (-1 star, queued as makeup)
    expect(await screen.findByText("1 + 1 = ?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /3/ }));
    expect(await screen.findByText(/Chưa đúng rồi/)).toBeInTheDocument();
    await waitFor(
      () => expect(screen.getByRole("button", { name: /Câu tiếp theo/ })).not.toBeDisabled(),
      { timeout: 2500 },
    );
    await user.click(screen.getByRole("button", { name: /Câu tiếp theo/ }));

    // Q2 right (+5 stars)
    expect(await screen.findByText("2 + 2 = ?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /4/ }));
    await user.click(await screen.findByRole("button", { name: /Câu tiếp theo/ }));

    // Makeup Q1 right (+2 stars) -> total = 5 - 1 + 2 = 6
    expect(await screen.findByText(/Câu bù \(\+2 ⭐\)/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /2/ }));
    await user.click(await screen.findByRole("button", { name: /Xem tổng kết sao/ }));
    expect(await screen.findByText("+6 ⭐")).toBeInTheDocument();

    // Open Store and redeem reward
    await user.click(screen.getByRole("button", { name: /Vào Cửa hàng đổi quà/ }));
    await user.click(await screen.findByText("1 cây kem mát lạnh"));
    await user.click(await screen.findByRole("button", { name: "✓ Đổi ngay" }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/api/tv/rewards/redeem"))).toBe(true);
    });
  });
});
