import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AlertProvider } from "../contexts/AlertContext";
import { KidWebApp } from "../kid/KidWebApp";
import {
  getPendingKidQuizzes,
  KID_STORAGE_KEYS,
  savePendingKidQuizzes,
  type PendingKidSubmission,
} from "../kid/kidApi";

const TOKEN = "kid-tok-12345678";
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const pending = (id: string): PendingKidSubmission => ({
  submission_id: id,
  child_id: "na",
  results: [],
  base_goal: 1,
  created_at_ms: 1,
});
const bootstrap = (extra: object = {}) => ({
  server_time: "",
  profiles: [
    {
      id: "na", name: "Bé Na", grade: "Lớp 4", avatar: "👧", color: "#000", bg_soft: "#fff",
      stars: 0, streak: 0, questions_to_unlock: 1, wrong_lock_sec: 1,
      today_used_min: 0, today_limit_min: 60, today_remaining_min: 60, ...extra,
    },
  ],
  subjects: [],
  rewards: [],
  recent_redemptions: [],
});
const question = (n: number) => ({
  id: `q${n}`, subject_id: "math", grade_group: "Lớp 4", topic: "", prompt: `Câu số ${n}?`,
  options: ["đúng", "sai"], answer_index: 0, explain: "", tts_text: null, image_url: null,
});
const renderKid = () =>
  render(
    <AlertProvider>
      <KidWebApp />
    </AlertProvider>,
  );

describe("Kid web sync", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.localStorage.setItem(KID_STORAGE_KEYS.token, TOKEN);
    window.history.replaceState({}, "", "/kid");
    vi.restoreAllMocks();
  });

  it("keeps a quiz queued during a sync and drops one the server will never accept", async () => {
    savePendingKidQuizzes([pending("deleted-child"), pending("ok")]);
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/quiz/complete")) {
        const id = JSON.parse(String(init?.body)).submission_id;
        if (id === "deleted-child") return json({ detail: "x" }, 404);
        savePendingKidQuizzes([...getPendingKidQuizzes(), pending("added-meanwhile")]);
        return json({});
      }
      return json(bootstrap());
    }));
    renderKid();
    expect(await screen.findByText(/Ví sao của Bé Na/)).toBeInTheDocument();
    expect(getPendingKidQuizzes().map((q) => q.submission_id)).toEqual(["added-meanwhile"]);
  });

  it("returns to pairing when the device token was revoked", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "TV token không hợp lệ." }, 401)));
    renderKid();
    expect(await screen.findByRole("button", { name: /Kết nối & Bắt đầu học/ })).toBeInTheDocument();
    expect(window.localStorage.getItem(KID_STORAGE_KEYS.token)).toBeNull();
  });

  it("asks the configured number of makeup questions and submits once on a double tap", async () => {
    let release: (r: Response) => void = () => {};
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/quiz/start")) {
        return json({ child_id: "na", questions: [1, 2, 3, 4, 5].map(question) });
      }
      if (url.includes("/quiz/complete")) return new Promise<Response>((r) => (release = r));
      return json(bootstrap({ wrong_penalty_extra_q: 3 }));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    renderKid();
    await user.click(await screen.findByRole("button", { name: /Bắt đầu làm 1 câu/ }));
    await user.click(await screen.findByRole("button", { name: /sai/ }));
    // Goal 1, one wrong answer, penalty 3 -> three correct answers are needed
    for (let i = 0; i < 3; i += 1) {
      const next = await screen.findByRole("button", { name: /Câu tiếp theo/ }, { timeout: 2500 });
      await user.click(next);
      await user.click(await screen.findByRole("button", { name: /đúng/ }));
    }
    const finish = await screen.findByRole("button", { name: /Xem tổng kết sao/ });
    await user.dblClick(finish);
    const sent = () => fetchMock.mock.calls.filter((c) => String(c[0]).includes("/quiz/complete")).length;
    await waitFor(() => expect(sent()).toBe(1));
    release(json({ stars_earned: 1, total_stars: 1 }));
    expect(await screen.findByText("+1 ⭐")).toBeInTheDocument();
    expect(sent()).toBe(1);
  });
});
