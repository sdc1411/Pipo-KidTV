import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { Modal } from "../components/Modal";
import { NumberInput } from "../components/NumberInput";

const mockProfile = {
  id: "na",
  name: "Bé Na",
  grade: "Lớp 4",
  grade_group: "Lớp 4",
  quiz_grades: ["Lớp 4"],
  avatar: "👧",
  color: "#E41E66",
  bg_soft: "#FCE7F3",
  stars: 60,
  streak: 5,
  last_active_date: "2026-12-28",
  unlock_mode: "session",
  require_quiz_to_unlock: true,
  questions_to_unlock: 5,
  session_duration_min: 30,
  wrong_penalty_extra_q: 1,
  wrong_lock_sec: 2,
  weekday_limit_min: 60,
  weekend_limit_min: 120,
  max_overtime_per_day: 2,
  allow_earn_by_quiz: true,
  child_pin_enabled: false,
  child_pin: "",
  child_pin_set: true,
  child_pin_length: 4,
  notify_on_unlock: true,
  star_reward_target: 50,
  star_reward_min: 15,
  subject_weights: { math: 50, eng: 50 },
  pinned_exam_packs: [],
  today_used_seconds: 900,
  today_used_min: 15,
  today_limit_min: 60,
  today_remaining_min: 45,
  today_bonus_min: 0,
  today_overtime_requests: 1,
  session_expires_at: null,
  blocked_schedules: [],
  apps: [
    {
      package_name: "com.android.settings",
      label: "Cài đặt hệ thống",
      is_system_locked: true,
      allowed: false,
      last_seen_at: "2026-12-28T10:00:00",
    },
  ],
};

function setupFetchMock(authenticated: boolean) {
  let savedZaloEnabled = false;
  let savedZaloChatIds = "";
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const json = (data: unknown, status = 200) =>
      new Response(JSON.stringify(data), {
        status,
        headers: { "Content-Type": "application/json" },
      });

    if (url.includes("/api/system/apk-share-link") && init?.method === "POST") {
      return json({
        url_path: "/api/tv/app-apk-share?sig=1999999999.abcdef0123456789abcdef0123456789",
        expires_in_sec: 900,
        version_name: "1.4.0",
      });
    }
    if (url.includes("/pairing-code") && init?.method === "POST") {
      return json({
        device_id: "dev_phone_2",
        device_name: "Tablet Minh",
        device_type: "tablet",
        code: "482913",
        expires_at: "2026-12-29T18:00:00",
        expires_in_sec: 300,
        server_url: "http://192.168.1.22:8091",
      });
    }
    if (url.includes("/api/rewards/stars/adjust") && init?.method === "POST") {
      return json({ ok: true, stars: 70, delta: 10 });
    }
    if (url.includes("/api/rewards/redemptions/") && url.endsWith("/decide")) {
      return json({ ok: true, status: "fulfilled", refunded_stars: 0 });
    }
    if (url.includes("/api/rewards/overview")) {
      return json({
        items: [
          {
            id: "rw_tv15",
            title: "+15 phút xem TV",
            icon: "⏱️",
            description: "Cộng ngay",
            star_cost: 50,
            reward_type: "tv_minutes",
            minutes_value: 15,
            child_id: "",
            enabled: true,
            sort_order: 0,
          },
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
            sort_order: 1,
          },
        ],
        redemptions: [
          {
            id: "rd_1",
            child_id: "na",
            child_name: "Bé Na",
            reward_id: "rw_cream",
            reward_title: "1 cây kem mát lạnh",
            reward_icon: "🍦",
            reward_type: "physical",
            star_cost: 40,
            minutes_value: 0,
            status: "pending",
            created_at: "2026-12-29T15:30:00",
          },
        ],
        star_stats: [
          {
            child_id: "na",
            name: "Bé Na",
            avatar: "👧",
            avatar_url: "",
            grade: "Lớp 4",
            color: "#E41E66",
            bg_soft: "#FCE7F3",
            stars: 60,
            streak: 5,
            total_earned: 100,
            total_spent: 40,
            pending_count: 1,
            badges_unlocked: 2,
            badges: [
              {
                id: "first_quiz",
                title: "Khởi đầu rực rỡ",
                icon: "🌟",
                description: "Hoàn thành bài tập đầu tiên",
                unlocked: true,
                progress: 1,
                target: 1,
              },
              {
                id: "stars_100",
                title: "Thợ săn 100 sao",
                icon: "⭐",
                description: "Tổng sao đã kiếm đạt 100 sao",
                unlocked: true,
                progress: 100,
                target: 100,
              },
            ],
          },
        ],
        transactions: [],
      });
    }
    if (url.includes("/api/devices") && init?.method === "POST" && !url.includes("rotate-token")) {
      const body = JSON.parse(String(init.body));
      return json(
        {
          id: "dev_phone_2",
          name: body.name,
          device_type: body.device_type,
          ip_address: body.ip_address ?? "",
          is_default: false,
          online: false,
          mode: "lock",
          active_child_id: null,
          active_child_name: null,
          active_app_package: null,
          active_app_label: "Chưa mở ứng dụng",
          session_remaining_sec: 0,
          adult_mode: false,
          adult_expires_at: null,
          apk_version: null,
          last_heartbeat_at: null,
          device_token: "phone-tok-123456",
        },
        201,
      );
    }
    if (url.includes("/api/devices")) {
      return json({
        devices: [
          {
            id: "dev_default",
            name: "FPT Play 650",
            device_type: "tv",
            ip_address: "192.168.1.65",
            is_default: true,
            online: true,
            mode: "watch",
            active_child_id: "na",
            active_child_name: "Bé Na",
            active_app_package: "com.google.android.youtube.tv",
            active_app_label: "YouTube",
            session_remaining_sec: 1200,
            adult_mode: false,
            adult_expires_at: null,
            apk_version: "1.2.0",
            accessibility_enabled: false,
            overlay_enabled: true,
            last_heartbeat_at: "2026-12-28T10:00:00",
          },
          {
            id: "dev_phone_1",
            name: "Điện thoại Bé Na",
            device_type: "phone",
            ip_address: "192.168.1.72",
            is_default: false,
            online: false,
            mode: "lock",
            active_child_id: null,
            active_child_name: null,
            active_app_package: null,
            active_app_label: "Chưa mở ứng dụng",
            session_remaining_sec: 0,
            adult_mode: false,
            adult_expires_at: null,
            apk_version: "1.2.0",
            accessibility_enabled: true,
            overlay_enabled: true,
            last_heartbeat_at: "2026-12-28T09:00:00",
          },
        ],
      });
    }
    if (url.includes("/api/auth/status")) return json({ authenticated });
    if (url.includes("/api/control/live")) {
      return json({
        online: true,
        mode: "watch",
        active_child_id: "na",
        active_child_name: "Bé Na",
        active_app_package: "com.google.android.youtube.tv",
        active_app_label: "YouTube",
        session_remaining_sec: 1200,
        adult_mode: false,
        adult_expires_at: null,
        apk_version: "1.0.0",
        accessibility_enabled: false,
        overlay_enabled: true,
        last_heartbeat_at: "2026-12-28T10:00:00",
      });
    }
    if (url.includes("/api/profiles")) return json({ profiles: [mockProfile] });
    if (url.includes("/api/overtime?status=pending")) {
      return json({
        requests: [
          {
            id: "ot_1",
            child_id: "na",
            child_name: "Bé Na",
            requested_minutes: 10,
            approved_minutes: null,
            reason: "Xem nốt tập phim",
            status: "pending",
            created_at: "2026-12-28T16:28:00",
          },
        ],
      });
    }
    if (url.includes("/api/overtime/ot_1/decide") && init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      return json({
        id: "ot_1",
        child_id: "na",
        child_name: "Bé Na",
        requested_minutes: 10,
        approved_minutes: body.approved_minutes ?? 10,
        status: body.decision === "approve" ? "approved" : "denied",
        reason: "Xem nốt tập phim",
        created_at: "2026-12-28T16:28:00",
      });
    }
    if (url.includes("/api/messages/templates")) {
      return json({ templates: [{ id: "t1", emoji: "🍽️", text: "Xuống ăn cơm con ơi!" }] });
    }
    if (url.includes("/api/messages")) return json({ messages: [] });
    if (url.includes("/api/subjects")) {
      return json({
        subjects: [
          {
            id: "math",
            name: "Toán",
            icon: "📐",
            color: "#E41E66",
            bg: "#FCE7F3",
            tts_enabled: false,
            is_builtin: true,
            has_generator: true,
            question_count: 5,
            sort_order: 0,
          },
        ],
      });
    }
    if (url.includes("/api/questions/exam-packs")) return json({ exam_packs: [] });
    if (url.includes("/api/questions/smart-import/analyze") && init?.method === "POST") {
      return json({
        mode: "tools",
        source_type: "text",
        detected_grade: "Lớp 3",
        detected_subject_name: "Tin học",
        matched_subject_id: null,
        suggested_exam_pack: "Ôn HK1 Tin học 3",
        resolved_grade: "Lớp 3",
        page_count: null,
        pages_processed: [],
        needs_multimodal: false,
        extracted_images: {},
        warnings: [],
        questions: [
          {
            subject_id: "",
            grade_group: "Lớp 3",
            topic: "Ôn thi",
            prompt: "Thiết bị nào dùng để gõ văn bản?",
            options: ["Bàn phím", "Loa", "Màn hình", "Chuột"],
            answer_index: 0,
            needs_answer_review: true,
            explain: "Bàn phím dùng để nhập chữ và số.",
            tts_text: null,
            image_url: null,
            needs_image: false,
            confidence: "low",
          },
        ],
      });
    }
    if (url.includes("/api/questions/smart-import/commit") && init?.method === "POST") {
      return json(
        {
          ok: true,
          saved_count: 1,
          subject_id: "sub_tin_hoc",
          exam_pack: "Ôn HK1 Tin học 3",
          pinned: true,
        },
        201,
      );
    }
    if (url.includes("/api/questions/bulk") && init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      return json({ ok: true, action: body.action, affected: body.ids.length });
    }
    if (url.includes("/api/questions")) return json({ questions: [], total: 0 });
    if (url.includes("/api/analytics/send-daily-report") && init?.method === "POST") {
      return json({ ok: true, report: "📊 TỔNG KẾT PIPO KIDTV" });
    }
    if (url.includes("/api/analytics/summary")) {
      const parsed = new URL(url, "http://localhost");
      const reqDays = Number(parsed.searchParams.get("days") ?? 7);
      const reqChild = parsed.searchParams.get("child_id");
      return json({
        days: reqDays,
        child_id: reqChild,
        profiles: [{ id: "na", name: "Bé Na", grade: "Lớp 4", color: "#E41E66", stars: 60, streak: 5 }],
        daily_series: [
          { date: "2026-12-22", by_child: { na: 40 } },
          { date: "2026-12-23", by_child: { na: 30 } },
          { date: "2026-12-24", by_child: { na: 50 } },
          { date: "2026-12-25", by_child: { na: 60 } },
          { date: "2026-12-26", by_child: { na: 45 } },
          { date: "2026-12-27", by_child: { na: 90 } },
          { date: "2026-12-28", by_child: { na: 15 } },
        ],
        total_attempts: 10,
        total_correct: 8,
        accuracy_pct: 80,
        by_subject: [],
        app_usage: [{ package_name: "com.google.android.youtube.tv", app_label: "YouTube", used_seconds: 900, used_minutes: 15 }],
        weakest_topics: [{ subject_id: "math", topic: "Tìm x", wrong: 2, total: 5 }],
      });
    }
    if (url.includes("/api/system/ai-connections") && init?.method === "POST" && !url.includes("/test") && !url.includes("/reorder")) {
      const body = JSON.parse(String(init.body));
      return json(
        {
          id: "ai_test_1",
          name: body.name,
          provider: body.provider,
          provider_label: "Google Gemini API",
          key_tail: "1234",
          key_masked: "••••1234",
          model: body.model,
          thinking_level: body.thinking_level,
          priority: 1,
          enabled: true,
          last_test_status: null,
          last_tested_at: null,
          created_at: "2026-12-28T10:00:00",
        },
        201,
      );
    }
    if (url.includes("/api/system/ai-connections")) {
      return json({
        connections: [],
        catalog: {
          gemini: {
            id: "gemini",
            label: "Google Gemini API",
            default_model: "gemini-2.5-flash",
            thinking_levels: ["", "low", "medium", "high", "xhigh"],
            suggested_models: ["gemini-2.5-flash", "gemini-2.5-pro"],
          },
          openai: {
            id: "openai",
            label: "OpenAI API",
            default_model: "gpt-4o-mini",
            thinking_levels: ["", "low", "medium", "high", "xhigh"],
            suggested_models: ["gpt-4o-mini", "gpt-4o"],
          },
          claude: {
            id: "claude",
            label: "Anthropic Claude API",
            default_model: "claude-sonnet-4-6",
            thinking_levels: ["", "low", "medium", "high", "xhigh", "max"],
            suggested_models: ["claude-sonnet-4-6", "claude-haiku-4-5"],
          },
        },
      });
    }
    if (url.includes("/api/system/zalo/discover-chats") && init?.method === "POST") {
      return json({
        ok: true,
        chats: [{ chat_id: "zalo_dad_1", display_name: "Bố" }],
        detail: "Đã tìm thấy 1 Zalo Chat ID!",
      });
    }
    if (url.includes("/api/system/settings") && init?.method === "PATCH") {
      const body = JSON.parse(String(init.body));
      if ("zalo_enabled" in body) savedZaloEnabled = Boolean(body.zalo_enabled);
      if ("zalo_chat_ids" in body) savedZaloChatIds = String(body.zalo_chat_ids ?? "");
      return json({
        warn1_min: 5,
        warn2_min: 1,
        show_mini_timer: true,
        tts_warning: true,
        sfx_enabled: true,
        tts_read_questions: true,
        standby_sec: 60,
        hdmi_cec_enabled: true,
        adult_auto_lock: "120",
        telegram_enabled: false,
        telegram_token_set: false,
        telegram_token_masked: "",
        telegram_chat_ids: "",
        zalo_enabled: savedZaloEnabled,
        zalo_token_set: Boolean(body.zalo_token),
        zalo_token_masked: body.zalo_token ? "••••1234" : "",
        zalo_chat_ids: savedZaloChatIds,
        web_push_enabled: false,
        web_push_subscribers: 0,
        ai_provider: "gemini",
        ai_model: "gemini-2.0-flash",
        ai_api_key_set: false,
        ai_api_key_masked: "",
        tv_apk_version_code: 1,
        tv_apk_version_name: "1.0.0",
        tv_device_ip: "192.168.1.65",
      });
    }
    if (url.includes("/api/system/push/test") && init?.method === "POST") {
      return json({ ok: true, sent: 1, total: 1, removed: 0, detail: "Đã gửi thông báo đẩy tới 1/1 thiết bị." });
    }
    if (url.includes("/api/control/trigger-update") && init?.method === "POST") {
      return json({ ok: true, delivered_tv_clients: 1 });
    }
    if (url.includes("/api/system/settings")) {
      return json({
        warn1_min: 5,
        warn2_min: 1,
        show_mini_timer: true,
        tts_warning: true,
        sfx_enabled: true,
        tts_read_questions: true,
        standby_sec: 60,
        hdmi_cec_enabled: true,
        adult_auto_lock: "120",
        telegram_enabled: false,
        telegram_token_set: false,
        telegram_token_masked: "",
        telegram_chat_ids: "",
        zalo_enabled: savedZaloEnabled,
        zalo_token_set: false,
        zalo_token_masked: "",
        zalo_chat_ids: savedZaloChatIds,
        web_push_enabled: false,
        web_push_supported: true,
        web_push_subscribers: 1,
        ai_provider: "gemini",
        ai_model: "gemini-2.0-flash",
        ai_api_key_set: false,
        ai_api_key_masked: "",
        tv_apk_version_code: 10,
        tv_apk_version_name: "1.0.9",
        tv_apk_available: true,
        tv_device_ip: "192.168.1.65",
      });
    }
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("PIPO KidTV Parent Web PWA", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("shows LoginScreen when unauthenticated", async () => {
    setupFetchMock(false);
    render(<App />);
    expect(await screen.findByLabelText("Mật khẩu quản trị")).toBeInTheDocument();
  });

  it("supports custom approved minutes on overtime requests and tab navigation", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    expect((await screen.findAllByText(/Bé Na/)).length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText(/\+10 phút/)).toBeInTheDocument();

    const customInput = screen.getByLabelText("Hoặc duyệt số phút tùy chỉnh:");
    await user.clear(customInput);
    await user.type(customInput, "5");
    await user.click(screen.getByRole("button", { name: /^Duyệt$/ }));

    await waitFor(() => {
      const decideCall = fetchMock.mock.calls.find((c) =>
        String(c[0]).includes("/api/overtime/ot_1/decide"),
      );
      expect(decideCall).toBeTruthy();
      expect(JSON.parse(String(decideCall?.[1]?.body))).toEqual({
        decision: "approve",
        approved_minutes: 5,
      });
    });

    // Navigate across tabs
    await user.click(screen.getByRole("button", { name: /Nhắn TV/ }));
    expect(await screen.findByRole("heading", { name: "Gửi thông báo lên TV" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Hồ sơ/ }));
    expect(await screen.findByRole("tab", { name: "Quy tắc" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Bài tập/ }));
    expect(await screen.findByRole("button", { name: /Môn mới/ })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Hệ thống/ }));
    expect(await screen.findByText("Báo cáo 7 ngày")).toBeInTheDocument();
  });

  it("returns to the login screen when the session is no longer valid", async () => {
    const base = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: /Nhắn TV/ }));
    expect(await screen.findByText(/Xuống ăn cơm con ơi!/)).toBeInTheDocument();

    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Phiên hết hạn" }), { status: 401 })),
    );
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });

    expect(await screen.findByLabelText("Mật khẩu quản trị")).toBeInTheDocument();
    expect(screen.getAllByText(/Phiên đăng nhập đã hết hạn/)).toHaveLength(1);
    vi.stubGlobal("fetch", base);
  });

  it("searches and pages the question bank on the server", async () => {
    const base = setupFetchMock(true);
    const bank = Array.from({ length: 120 }, (_, i) => ({
      id: `q${i}`,
      subject_id: "math",
      grade_group: "Lớp 4",
      topic: "T",
      prompt: `Câu hỏi số ${i}`,
      options: ["1", "2", "3", "4"],
      answer_index: 0,
      explain: "",
      tts_text: null,
      image_url: null,
      exam_pack: "",
      source: "manual",
      enabled: true,
      created_at: "2026-12-28T10:00:00",
    }));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(String(input), "http://localhost");
        if (url.pathname !== "/api/questions") return base(input, init);
        const p = url.searchParams;
        const hits = bank.filter((q) => q.prompt.includes(p.get("search") ?? ""));
        const from = Number(p.get("offset") ?? 0);
        return new Response(
          JSON.stringify({ questions: hits.slice(from, from + Number(p.get("limit"))), total: hits.length }),
          { status: 200 },
        );
      }),
    );
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: /Bài tập/ }));

    expect(await screen.findByText("120 câu hỏi")).toBeInTheDocument();
    expect(screen.queryByText("Câu hỏi số 50")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Xem thêm (còn 70 câu)" }));
    expect(await screen.findByText("Câu hỏi số 50")).toBeInTheDocument();
    expect(screen.getByText("Câu hỏi số 0")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText(/Tìm câu hỏi/), "số 119");
    // Typing is debounced, and a busy machine can need more than the default second.
    expect(await screen.findByText("1 câu hỏi", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByText("Câu hỏi số 119")).toBeInTheDocument();
  });

  it("keeps Modal open when clicking overlay backdrop (Modal Safety)", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(
      <Modal open title="Kiểm tra an toàn" onClose={onClose}>
        <div>Nội dung đang nhập</div>
      </Modal>,
    );
    await user.click(screen.getByRole("dialog"));
    expect(onClose).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Đóng" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("supports 2-step Smart Exam Import flow and pinning", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Bài tập/ }));
    await user.click(await screen.findByRole("button", { name: /Import đề thi/ }));

    expect(await screen.findByText("Import đề thi", { selector: "h3" })).toBeInTheDocument();
    // Toggle (i) info tip
    await user.click(screen.getByRole("button", { name: "Giải thích chế độ phân tích" }));
    expect(await screen.findByText(/Offline:/)).toBeInTheDocument();
    // Switch to paste tab
    await user.click(screen.getByRole("button", { name: /Dán nội dung/ }));
    const textarea = screen.getByPlaceholderText(/Câu 1: 1 \+ 1/);
    await user.type(textarea, "Câu 1: Thiết bị nào dùng để gõ? A. Bàn phím B. Loa C. Màn hình D. Chuột");
    await user.click(screen.getByRole("button", { name: /Bé Na/ }));
    await user.click(screen.getByRole("button", { name: /Phân tích đề thi/ }));

    expect(await screen.findByText("Duyệt câu hỏi trước khi lưu")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Thiết bị nào dùng để gõ văn bản?")).toBeInTheDocument();

    // An answer nobody confirmed must not reach the bank.
    await user.click(screen.getByRole("button", { name: /Lưu 1 câu vào kho/ }));
    expect(await screen.findByText(/Còn 1 câu chưa xác nhận đáp án đúng \(câu 1\)/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/smart-import/commit"))).toBe(false);

    await user.click(screen.getByTitle("Đặt A là đáp án đúng"));
    await user.click(screen.getByRole("button", { name: /Lưu 1 câu vào kho/ }));

    await waitFor(() => {
      const commitCall = fetchMock.mock.calls.find((c) =>
        String(c[0]).includes("/api/questions/smart-import/commit"),
      );
      expect(commitCall).toBeTruthy();
      const body = JSON.parse(String(commitCall?.[1]?.body));
      expect(body.exam_pack).toBe("Ôn HK1 Tin học 3");
      expect(body.assign_child_ids).toEqual(["na"]);
      expect(body.pin_exam_pack).toBe(true);
      expect(body.new_subject?.name).toBe("Tin học");
    });
  });

  it("allows adding an AI connection with model and thinking level in SystemTab", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Hệ thống/ }));
    await user.click(await screen.findByRole("button", { name: /Thêm kết nối/ }));

    expect(await screen.findByText("Thêm kết nối AI (API Key)")).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText(/Gemini nhà/), "Gemini Nhà");
    await user.type(screen.getByPlaceholderText(/Dán API Key/), "AIzaSy-TEST-KEY-1234");
    await user.click(screen.getByRole("button", { name: /Lưu kết nối/ }));

    await waitFor(() => {
      const addCall = fetchMock.mock.calls.find(
        (c) => String(c[0]).includes("/api/system/ai-connections") && c[1]?.method === "POST",
      );
      expect(addCall).toBeTruthy();
      const body = JSON.parse(String(addCall?.[1]?.body));
      expect(body.name).toBe("Gemini Nhà");
      expect(body.provider).toBe("gemini");
      expect(body.model).toBe("gemini-2.5-flash");
      expect(body.thinking_level).toBe("medium");
    });
  });

  it("auto-saves discovered Zalo Chat ID and enables Zalo toggle", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Hệ thống/ }));
    await user.click(await screen.findByRole("button", { name: "Lấy ID" }));

    await waitFor(() => {
      const patchCall = fetchMock.mock.calls.find(
        (c) => String(c[0]).includes("/api/system/settings") && c[1]?.method === "PATCH",
      );
      expect(patchCall).toBeTruthy();
      const body = JSON.parse(String(patchCall?.[1]?.body));
      expect(body.zalo_chat_ids).toBe("zalo_dad_1");
      expect(body.zalo_enabled).toBe(true);
      expect(screen.getByRole("button", { name: "Bật tắt Zalo Bot" })).toHaveClass("on");
    });
  });

  it("allows clearing all digits in NumberInput and restores/clamps on blur", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(
      <NumberInput
        aria-label="Số phút"
        value={60}
        min={10}
        max={180}
        fallback={30}
        onChange={onChange}
      />,
    );
    const input = screen.getByLabelText("Số phút") as HTMLInputElement;
    expect(input.value).toBe("60");
    await user.clear(input);
    expect(input.value).toBe("");
    await user.tab();
    expect(input.value).toBe("30");
    expect(onChange).toHaveBeenLastCalledWith(30);

    await user.click(input);
    await user.clear(input);
    await user.type(input, "250");
    expect(input.value).toBe("250");
    await user.tab();
    expect(input.value).toBe("180");
    expect(onChange).toHaveBeenLastCalledWith(180);
  });

  it("switches ProfilesTab sub-tabs and hides template delete until Quản lý is clicked", async () => {
    setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    // MessagesTab safe delete
    await user.click(await screen.findByRole("button", { name: /Nhắn TV/ }));
    expect(await screen.findByText(/Xuống ăn cơm con ơi!/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Xóa mẫu/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Quản lý" }));
    expect(screen.getByLabelText(/Xóa mẫu/)).toBeInTheDocument();

    // ProfilesTab 4 sub-tabs
    await user.click(screen.getByRole("button", { name: /Hồ sơ/ }));
    expect(await screen.findByText("Làm bài tập để mở TV")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Giờ giấc" }));
    expect(await screen.findByText("Hạn mức trong ngày")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Bài tập" }));
    expect(await screen.findByText("Ghim bộ đề ôn thi")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Ứng dụng" }));
    expect(await screen.findByText("Cài đặt hệ thống")).toBeInTheDocument();
  });

  it("enables Web Push controls and triggers TV OTA update from SystemTab", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Hệ thống/ }));

    const pushToggle = await screen.findByRole("button", { name: "Bật tắt Web Push" });
    expect(pushToggle).not.toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Test Web Push" }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/api/system/push/test"))).toBe(true);
    });

    expect((await screen.findAllByText("Có bản mới")).length).toBeGreaterThanOrEqual(1);
    await user.click(screen.getAllByRole("button", { name: /Cập nhật TV/ })[0]);
    await waitFor(() => {
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/api/control/trigger-update"))).toBe(true);
    });
  });

  it("shows guard protection warning in LiveTab and hashed PIN placeholder in ProfilesTab", async () => {
    setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("Lớp bảo vệ trên FPT Play 650 đang bị tắt")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Hồ sơ/ }));
    await user.click(await screen.findByRole("button", { name: "Bật tắt PIN riêng" }));
    expect(
      await screen.findByPlaceholderText(/Đã đặt PIN riêng/),
    ).toBeInTheDocument();
  });

  it("filters analytics by days/child, shows app usage, and sends daily report", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Hệ thống/ }));
    expect(await screen.findByText("YouTube: 15p")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "14 ngày" }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).includes("/api/analytics/summary?days=14")),
      ).toBe(true);
    });

    await user.click(screen.getByRole("button", { name: "Bé Na" }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) =>
          String(c[0]).includes("/api/analytics/summary?days=14&child_id=na"),
        ),
      ).toBe(true);
    });

    await user.click(screen.getByRole("button", { name: /Gửi tổng kết ngay/ }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).includes("/api/analytics/send-daily-report")),
      ).toBe(true);
    });
  });

  it("supports switching devices in LiveTab, targeting in MessagesTab, and adding a phone in SystemTab", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    // LiveTab switcher
    expect(await screen.findByText("1/2 thiết bị")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Điện thoại Bé Na/ }));
    await user.click(screen.getByRole("button", { name: /Khóa TV/ }));
    await waitFor(() => {
      const lockCall = fetchMock.mock.calls.find((c) => String(c[0]).includes("/api/control/lock"));
      expect(lockCall).toBeTruthy();
      expect(JSON.parse(String(lockCall?.[1]?.body))).toEqual({ device_id: "dev_phone_1" });
    });

    // MessagesTab targeting
    await user.click(screen.getByRole("button", { name: /Nhắn TV/ }));
    await user.click(await screen.findByRole("button", { name: /Điện thoại Bé Na/ }));
    await user.type(screen.getByLabelText("Nội dung tin nhắn"), "Đi ngủ nhé");
    await user.click(screen.getByRole("button", { name: /Gửi lên TV ngay/ }));
    await waitFor(() => {
      const msgCall = fetchMock.mock.calls.find((c) => String(c[0]).includes("/api/messages/send"));
      expect(msgCall).toBeTruthy();
      expect(JSON.parse(String(msgCall?.[1]?.body)).device_id).toBe("dev_phone_1");
    });

    // SystemTab add Android device
    await user.click(screen.getByRole("button", { name: /Hệ thống/ }));
    await user.click(await screen.findByRole("button", { name: /Thêm thiết bị/ }));
    await user.type(screen.getByPlaceholderText(/Điện thoại Bé Na/), "Tablet Minh");
    await user.click(screen.getByRole("button", { name: /Tạo thiết bị/ }));
    await waitFor(() => {
      const createCall = fetchMock.mock.calls.find(
        (c) => String(c[0]).includes("/api/devices") && c[1]?.method === "POST",
      );
      expect(createCall).toBeTruthy();
      expect(JSON.parse(String(createCall?.[1]?.body)).name).toBe("Tablet Minh");
    });
  });

  it("shows Rewards & Stars sub-tab inside LiveTab (keeping 5 bottom tabs) and supports avatar upload UI", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    // Exactly 5 tabs in bottom navigation
    const nav = await screen.findByRole("navigation", { name: "Điều hướng chính" });
    expect(nav.querySelectorAll("button").length).toBe(5);

    // Reminder banner visible while on TV control sub-tab
    expect(
      await screen.findByText(/Có 1 yêu cầu đổi quà đang chờ Bố Mẹ trao/),
    ).toBeInTheDocument();

    // Open Rewards & Stars sub-tab inside Live
    await user.click(screen.getByRole("tab", { name: /Quà tặng & Sao/ }));
    expect(await screen.findByText("Thống kê sao từng bé")).toBeInTheDocument();
    expect(screen.getByText(/Bé Na · 1 cây kem mát lạnh/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Đã trao quà/ }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) =>
          String(c[0]).includes("/api/rewards/redemptions/rd_1/decide"),
        ),
      ).toBe(true);
    });

    await user.click(screen.getByRole("button", { name: /\+10 ⭐ Dọn đồ chơi/ }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).includes("/api/rewards/stars/adjust")),
      ).toBe(true);
    });

    // Avatar upload control available in ProfilesTab -> Edit profile modal (no legacy star inputs/button)
    await user.click(screen.getByRole("button", { name: /Hồ sơ/ }));
    expect(screen.queryByRole("button", { name: "Đổi sao" })).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Sửa thông tin hồ sơ" }));
    expect(await screen.findByRole("button", { name: /Tải ảnh đại diện/ })).toBeInTheDocument();
    expect(screen.queryByLabelText("Mốc sao cần đổi")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Phút thưởng")).not.toBeInTheDocument();
  });

  it("opens 6-digit pairing code modal and displays Backup & Restore controls in SystemTab", async () => {
    const fetchMock = setupFetchMock(true);
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Hệ thống/ }));
    expect(await screen.findByText(/Sao lưu & Khôi phục dữ liệu/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Tải bản sao lưu/ })).toHaveAttribute(
      "href",
      "/api/system/backup",
    );
    expect(screen.getByRole("button", { name: /Khôi phục dữ liệu/ })).toBeInTheDocument();

    const pairBtns = await screen.findAllByRole("button", { name: /Mã 6 số/ });
    await user.click(pairBtns[0]);
    expect(await screen.findByText("482 913")).toBeInTheDocument();
    await waitFor(() => {
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/pairing-code"))).toBe(true);
    });
    const kidQr = screen.getByRole("img", { name: "Mã QR mở trang học /kid" });
    expect(kidQr.getAttribute("data-qr-value")).toContain("/kid?code=482913");

    await user.click(screen.getByRole("tab", { name: "Quét tải APK (15p)" }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).includes("/api/system/apk-share-link")),
      ).toBe(true);
    });
    const apkQr = await screen.findByRole("img", { name: "Mã QR tải file APK Android" });
    expect(apkQr.getAttribute("data-qr-value")).toContain("/api/tv/app-apk-share?sig=");

    expect(screen.getByRole("link", { name: /Tải APK/ })).toHaveAttribute("href", "/api/tv/app-apk");
    expect(screen.getByRole("button", { name: /Chép link \/kid \(iPhone\/iPad\)/ })).toBeInTheDocument();
    const shareApkBtns = screen.getAllByRole("button", { name: /Chép link tải APK \(15p\)/ });
    await user.click(shareApkBtns[0]);
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.filter((c) => String(c[0]).includes("/api/system/apk-share-link")).length,
      ).toBeGreaterThanOrEqual(2);
    });
  });

  it("supports bulk select/disable/delete and CSV/JSON export links in BankTab", async () => {
    const base = setupFetchMock(true);
    const sampleQuestions = [
      {
        id: "q1",
        subject_id: "math",
        grade_group: "Lớp 4",
        topic: "Cộng",
        prompt: "1 + 1 bằng mấy?",
        options: ["1", "2", "3", "4"],
        answer_index: 1,
        explain: "2",
        tts_text: null,
        image_url: null,
        exam_pack: "",
        source: "manual",
        enabled: true,
        created_at: "2026-12-28T10:00:00",
      },
      {
        id: "q2",
        subject_id: "math",
        grade_group: "Lớp 4",
        topic: "Trừ",
        prompt: "5 - 2 bằng mấy?",
        options: ["1", "2", "3", "4"],
        answer_index: 2,
        explain: "3",
        tts_text: null,
        image_url: null,
        exam_pack: "",
        source: "manual",
        enabled: true,
        created_at: "2026-12-28T09:59:00",
      },
    ];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://localhost");
      if (url.pathname === "/api/questions" && (!init?.method || init.method === "GET")) {
        return new Response(
          JSON.stringify({ questions: sampleQuestions, total: sampleQuestions.length }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return base(input, init);
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: /Bài tập/ }));
    expect(await screen.findByText("1 + 1 bằng mấy?")).toBeInTheDocument();

    // Filter by math & grade Lớp 4 -> export links reflect active filters
    await user.click(screen.getByRole("button", { name: /Toán/ }));
    await user.click(screen.getByRole("button", { name: "Lớp 4" }));

    const csvLink = screen.getByRole("link", { name: /Xuất CSV/ });
    const jsonLink = screen.getByRole("link", { name: /Xuất JSON/ });
    expect(csvLink).toHaveAttribute(
      "href",
      "/api/questions/export?format=csv&subject_id=math&grade_group=L%E1%BB%9Bp+4",
    );
    expect(jsonLink).toHaveAttribute(
      "href",
      "/api/questions/export?format=json&subject_id=math&grade_group=L%E1%BB%9Bp+4",
    );

    // Enable bulk mode -> select all -> disable -> re-select -> delete with confirm
    await user.click(screen.getByRole("button", { name: /Chọn nhiều/ }));
    await user.click(screen.getByRole("button", { name: "Chọn tất cả" }));
    expect(screen.getByText("Đã chọn 2 câu")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Tắt" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        (c) => String(c[0]).includes("/api/questions/bulk") && c[1]?.method === "POST",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ ids: ["q1", "q2"], action: "disable" });
    });

    await user.click(screen.getByRole("button", { name: "Chọn tất cả" }));
    await user.click(screen.getByRole("button", { name: /^Xóa$/ }));
    expect(await screen.findByText("Xóa các câu hỏi đã chọn?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Xóa câu đã chọn" }));

    await waitFor(() => {
      const delCall = fetchMock.mock.calls.find(
        (c) =>
          String(c[0]).includes("/api/questions/bulk") &&
          String(c[1]?.body).includes('"delete"'),
      );
      expect(delCall).toBeTruthy();
      expect(JSON.parse(String(delCall?.[1]?.body))).toEqual({ ids: ["q1", "q2"], action: "delete" });
    });
  });

  it("supports editing a question answer/grade, reclassifying an exam pack, and viewing badges", async () => {
    const base = setupFetchMock(true);
    const samplePackQ = [
      {
        id: "q_edit_1",
        subject_id: "math",
        grade_group: "Lớp 4",
        topic: "Hình học",
        prompt: "Hình nào có 4 cạnh bằng nhau?",
        options: ["Hình vuông", "Hình tròn", "Hình tam giác", "Hình thang"],
        answer_index: 1,
        explain: "Cũ",
        tts_text: null,
        image_url: null,
        exam_pack: "Đề toán lớp 3 HK1",
        source: "import",
        enabled: true,
        created_at: "2026-12-28T10:00:00",
      },
    ];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://localhost");
      if (url.pathname === "/api/questions/exam-packs" && (!init?.method || init.method === "GET")) {
        return new Response(
          JSON.stringify({
            exam_packs: [
              {
                exam_pack: "Đề toán lớp 3 HK1",
                subject_id: "math",
                subject_name: "Toán",
                grade_group: "Lớp 4",
                question_count: 1,
                image_count: 0,
                created_at: "2026-12-28T10:00:00",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.pathname === "/api/questions" && (!init?.method || init.method === "GET")) {
        return new Response(
          JSON.stringify({ questions: samplePackQ, total: samplePackQ.length }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.pathname === "/api/questions/q_edit_1" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        return new Response(JSON.stringify({ ...samplePackQ[0], ...body }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.pathname.startsWith("/api/questions/exam-packs/") && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        return new Response(
          JSON.stringify({ ok: true, exam_pack: body.new_name || "Đề toán lớp 3 HK1", updated: 1 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return base(input, init);
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(<App />);

    // Live -> Quà tặng & Sao -> badges visible & expandable
    await user.click(await screen.findByRole("tab", { name: /Quà tặng & Sao/ }));
    expect(await screen.findByText(/Huy hiệu 2\/2/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Xem" }));
    expect(await screen.findByText(/Khởi đầu rực rỡ/)).toBeInTheDocument();

    // BankTab -> Edit single question answer & grade
    await user.click(screen.getByRole("button", { name: /Bài tập/ }));
    expect(await screen.findByText("Hình nào có 4 cạnh bằng nhau?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sửa câu hỏi" }));
    await user.selectOptions(screen.getByLabelText("Đáp án đúng"), "0");
    await user.selectOptions(screen.getByLabelText("Lớp học"), "Lớp 3");
    await user.click(screen.getByRole("button", { name: "Lưu thay đổi" }));

    await waitFor(() => {
      const patchQ = fetchMock.mock.calls.find(
        (c) => String(c[0]).includes("/api/questions/q_edit_1") && c[1]?.method === "PATCH",
      );
      expect(patchQ).toBeTruthy();
      const body = JSON.parse(String(patchQ?.[1]?.body));
      expect(body.answer_index).toBe(0);
      expect(body.grade_group).toBe("Lớp 3");
    });

    // BankTab -> Filter by pack -> Sửa lớp/môn whole pack
    await user.click(screen.getByRole("button", { name: /Đề toán lớp 3 HK1/ }));
    await user.click(await screen.findByRole("button", { name: /Sửa lớp\/môn/ }));
    await user.selectOptions(screen.getByLabelText("Chuyển sang lớp"), "Lớp 3");
    await user.click(screen.getByRole("button", { name: "Áp dụng cho cả bộ đề" }));

    await waitFor(() => {
      const patchPack = fetchMock.mock.calls.find(
        (c) =>
          String(c[0]).includes("/api/questions/exam-packs/") && c[1]?.method === "PATCH",
      );
      expect(patchPack).toBeTruthy();
      // Only what the parent changed: a pack may hold several subjects.
      expect(JSON.parse(String(patchPack?.[1]?.body))).toEqual({ grade_group: "Lớp 3" });
    });
  });
});
