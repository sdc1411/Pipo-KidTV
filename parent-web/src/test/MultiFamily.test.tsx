import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import type { AuthMeResponse, FamilySummary, UserRole } from "../types";

function makeMe(role: UserRole, familyStatus: "active" | "suspended" | "expired" = "active"): AuthMeResponse {
  return {
    user: {
      id: role === "member" ? "usr_lan" : role === "owner" ? "usr_minh" : "usr_admin",
      username: role === "member" ? "me.lan" : role === "owner" ? "bo.minh" : "admin",
      display_name: role === "member" ? "Mẹ Lan" : role === "owner" ? "Bố Minh" : "Quản trị viên",
      avatar_emoji: role === "member" ? "👩" : role === "owner" ? "👨" : "👑",
      role,
      family_id: role === "super_admin" ? "fam_owner" : "fam_minh",
    },
    family: {
      id: role === "super_admin" ? "fam_owner" : "fam_minh",
      name: role === "super_admin" ? "Nhà tôi" : "Nhà anh Minh",
      status: familyStatus,
      expires_at: role === "super_admin" ? null : "2027-12-30",
      limits: { max_children: 3, max_devices: 3, ai_monthly_quota: 10 },
      usage: { children: 1, devices: 1, ai_used: 3 },
    },
    permissions: {
      manage_members: role === "owner" || role === "super_admin",
      manage_family_settings: role === "owner" || role === "super_admin",
      manage_platform: role === "super_admin",
      manage_children: true,
      manage_devices: true,
      operate_daily: true,
    },
  };
}

function makeSummary(me: AuthMeResponse): FamilySummary {
  return {
    family: {
      id: me.family.id,
      name: me.family.name,
      status: me.family.status,
      expires_at: me.family.expires_at,
      days_left: me.family.expires_at ? 10 : null,
      expiring_soon: Boolean(me.family.expires_at),
      created_at: "2026-12-30T10:00:00",
    },
    limits: {
      max_children: 3,
      max_devices: 3,
      ai_monthly_quota: 10,
      unlimited_children: false,
      unlimited_devices: false,
    },
    usage: {
      children: 1,
      devices: 1,
      devices_online: 1,
      members: 2,
      ai_used_month: 3,
      ai_month: "2026-12",
      has_own_key: false,
      has_own_ai_key: false,
    } as FamilySummary["usage"],
    permissions: me.permissions,
  };
}

function setupMultiFamilyMock(opts: {
  authenticated?: boolean;
  role?: UserRole;
  familyStatus?: "active" | "suspended" | "expired";
}) {
  const me = makeMe(opts.role ?? "owner", opts.familyStatus ?? "active");
  const summary = makeSummary(me);
  let familiesState = [
    {
      id: "fam_owner",
      name: "Nhà tôi",
      status: "active",
      effective_status: "active",
      expiring_soon: false,
      days_left: null,
      max_children: 99,
      max_devices: 99,
      ai_monthly_quota: 999,
      expires_at: null,
      notes: "",
      created_at: "2026-12-01T10:00:00",
      owner_username: "admin",
      owner_display_name: "Admin",
      members_count: 1,
      children_count: 2,
      devices_total: 2,
      devices_online: 2,
      ai_used: 5,
      has_byok: true,
      is_owner_family: true,
    },
    {
      id: "fam_minh",
      name: "Nhà anh Minh",
      status: "active",
      effective_status: "active",
      expiring_soon: false,
      days_left: 365,
      max_children: 3,
      max_devices: 3,
      ai_monthly_quota: 10,
      expires_at: "2027-12-30",
      notes: "",
      created_at: "2026-12-15T10:00:00",
      owner_username: "bo.minh",
      owner_display_name: "Bố Minh",
      members_count: 2,
      children_count: 2,
      devices_total: 1,
      devices_online: 1,
      ai_used: 3,
      has_byok: false,
      is_owner_family: false,
    },
  ];
  let codesState = [
    {
      id: "act_1",
      code: "PIPO-1234-ABCD",
      note: "Tặng anh Minh",
      max_children: 3,
      max_devices: 3,
      ai_monthly_quota: 10,
      duration_days: 365,
      valid_until: null,
      status: "unused",
      effective_status: "unused",
      invite_url: "https://kidtv.pipotools.io.vn/?invite=PIPO-1234-ABCD",
      created_at: "2026-12-30T10:00:00",
    },
  ];
  let aiRouting = "own_first";

  const json = (data: unknown, status = 200) =>
    new Response(JSON.stringify(data), {
      status,
      headers: { "Content-Type": "application/json" },
    });

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.pathname === "/api/auth/status") {
      return json({ authenticated: opts.authenticated ?? true });
    }
    if (url.pathname === "/api/auth/me") return json(me);
    if (url.pathname === "/api/auth/login" && method === "POST") {
      return json({ ok: true, token: "tok-123", user: me.user });
    }
    if (url.pathname === "/api/auth/activation/check" && method === "POST") {
      return json({
        ok: true,
        code: "PIPO-8K4M-92QX",
        note: "Quà bạn thân",
        limits: { max_children: 3, max_devices: 2, ai_monthly_quota: 15 },
        duration_days: 365,
        valid_until: null,
        estimated_expires_at: "2027-12-30",
      });
    }
    if (url.pathname === "/api/auth/activation/complete" && method === "POST") {
      return json({ ok: true, token: "tok-new", user: me.user }, 201);
    }

    if (url.pathname === "/api/family/summary") return json(summary);
    if (url.pathname === "/api/family/members" && method === "GET") {
      return json({
        members: [
          {
            id: "usr_minh",
            family_id: "fam_minh",
            username: "bo.minh",
            display_name: "Bố Minh",
            avatar_emoji: "👨",
            role: "owner",
            active: true,
            created_by: "",
            created_at: "2026-12-15T10:00:00",
            last_login_at: null,
          },
          {
            id: "usr_lan",
            family_id: "fam_minh",
            username: "me.lan",
            display_name: "Mẹ Lan",
            avatar_emoji: "👩",
            role: "member",
            active: true,
            created_by: "usr_minh",
            created_at: "2026-12-16T10:00:00",
            last_login_at: null,
          },
        ],
      });
    }
    if (url.pathname === "/api/family/members" && method === "POST") {
      const body = JSON.parse(String(init?.body));
      return json(
        {
          id: "usr_new",
          family_id: "fam_minh",
          username: body.username,
          display_name: body.display_name,
          avatar_emoji: body.avatar_emoji,
          role: "member",
          active: true,
          created_by: "usr_minh",
          created_at: "2026-12-30T10:00:00",
          last_login_at: null,
          temp_password: "Pipo@7788",
        },
        201,
      );
    }
    if (url.pathname === "/api/family/members/usr_lan/reset-password" && method === "POST") {
      return json({ ok: true, id: "usr_lan", username: "me.lan", temp_password: "Pipo@9900" });
    }
    if (url.pathname === "/api/family/audit") {
      const actor = url.searchParams.get("actor_user_id");
      const allItems = [
        {
          id: "aud_1",
          actor_user_id: "usr_lan",
          actor_name: "👩 Mẹ Lan",
          actor_kind: "user",
          category: "reward",
          action: "fulfilled",
          target_type: "reward_redemption",
          target_id: "rd_1",
          summary: "👩 Mẹ Lan xác nhận trao 1 cây kem cho Bé Bông",
          meta: {},
          created_at: "2026-12-30T14:20:00",
        },
        {
          id: "aud_2",
          actor_user_id: "usr_minh",
          actor_name: "👨 Bố Minh",
          actor_kind: "user",
          category: "overtime",
          action: "approved",
          target_type: "overtime_request",
          target_id: "ot_1",
          summary: "👨 Bố Minh duyệt xin thêm +10 phút cho Bé Bông",
          meta: {},
          created_at: "2026-12-30T13:05:00",
        },
      ];
      return json({
        items: actor ? allItems.filter((i) => i.actor_user_id === actor) : allItems,
        actors: [
          {
            id: "usr_minh",
            username: "bo.minh",
            display_name: "Bố Minh",
            avatar_emoji: "👨",
            label: "👨 Bố Minh",
            role: "owner",
            active: true,
          },
          {
            id: "usr_lan",
            username: "me.lan",
            display_name: "Mẹ Lan",
            avatar_emoji: "👩",
            label: "👩 Mẹ Lan",
            role: "member",
            active: true,
          },
        ],
      });
    }
    if (url.pathname === "/api/family/ai-usage") {
      return json({
        month: "2026-12",
        used: 3,
        quota: 10,
        remaining: 7,
        unlimited: false,
        ai_routing: aiRouting,
        has_own_key: false,
        own_connections_count: 0,
        system_pool_available: true,
      });
    }
    if (url.pathname === "/api/family/ai-settings" && method === "PUT") {
      const body = JSON.parse(String(init?.body));
      aiRouting = body.ai_routing;
      return json({
        ai_routing: aiRouting,
        has_own_key: false,
        own_connections_count: 0,
        system_pool_available: true,
      });
    }

    if (url.pathname === "/api/admin/stats") {
      return json({
        families: { total: 2, active: 2, expiring: 0, expired: 0, suspended: 0 },
        devices: { total: 3, online: 3, online_tv: 2, online_mobile: 1 },
        activation_codes_unused: codesState.filter((c) => c.effective_status === "unused").length,
        ai_usage: { month: "2026-12", used: 8, cap: 150 },
        server: {
          version: "1.4.1",
          apk_version_name: "1.4.1",
          apk_version_code: 15,
          public_base_url: "https://kidtv.pipotools.io.vn",
        },
      });
    }
    if (url.pathname === "/api/admin/families" && method === "GET") {
      return json({ families: familiesState });
    }
    if (url.pathname === "/api/admin/families/fam_minh/suspend" && method === "POST") {
      familiesState = familiesState.map((f) =>
        f.id === "fam_minh" ? { ...f, status: "suspended", effective_status: "suspended" } : f,
      );
      return json(familiesState[1]);
    }
    if (url.pathname === "/api/admin/activation-codes" && method === "GET") {
      return json({ codes: codesState });
    }
    if (url.pathname === "/api/admin/activation-codes" && method === "POST") {
      const newCode = {
        id: "act_2",
        code: "PIPO-9999-ZZZZ",
        note: "Test mới",
        max_children: 3,
        max_devices: 3,
        ai_monthly_quota: 10,
        duration_days: 365,
        valid_until: null,
        status: "unused",
        effective_status: "unused",
        invite_url: "https://kidtv.pipotools.io.vn/?invite=PIPO-9999-ZZZZ",
        created_at: "2026-12-30T11:00:00",
      };
      codesState = [newCode, ...codesState];
      return json({ codes: [newCode] }, 201);
    }
    if (url.pathname === "/api/admin/platform") {
      return json({
        public_base_url: "https://kidtv.pipotools.io.vn",
        default_ai_monthly_quota: 10,
        server_ai_monthly_cap: 150,
        tv_apk_version_code: 15,
        tv_apk_version_name: "1.4.1",
        tv_apk_available: true,
        apk_distribution: [{ version: "1.4.1", count: 3 }],
      });
    }

    if (url.pathname === "/api/control/live") {
      return json({
        online: true,
        mode: "lock",
        active_child_id: null,
        active_child_name: null,
        active_app_package: null,
        active_app_label: "Đang khóa",
        session_remaining_sec: 0,
        adult_mode: false,
        adult_expires_at: null,
        apk_version: "1.4.1",
        last_heartbeat_at: null,
      });
    }
    if (url.pathname === "/api/devices") return json({ devices: [] });
    if (url.pathname === "/api/profiles") return json({ profiles: [] });
    if (url.pathname === "/api/overtime") return json({ requests: [] });
    if (url.pathname === "/api/rewards/overview") {
      return json({ items: [], redemptions: [], star_stats: [], transactions: [] });
    }
    if (url.pathname === "/api/messages/templates") return json({ templates: [] });
    if (url.pathname === "/api/messages") return json({ messages: [] });
    if (url.pathname === "/api/subjects") {
      return json({
        subjects: [
          {
            id: "math",
            family_id: null,
            is_shared: true,
            name: "Toán",
            icon: "📐",
            color: "#E41E66",
            bg: "#FCE7F3",
            tts_enabled: false,
            is_builtin: true,
            has_generator: true,
            question_count: 1,
            sort_order: 0,
          },
        ],
      });
    }
    if (url.pathname === "/api/questions/exam-packs") return json({ exam_packs: [] });
    if (url.pathname === "/api/questions") {
      const scope = url.searchParams.get("scope") ?? "all";
      const sharedQ = {
        id: "q_shared_1",
        family_id: null,
        is_shared: true,
        subject_id: "math",
        grade_group: "Lớp 4",
        topic: "Chuẩn",
        prompt: "Câu hỏi chuẩn của Pipo?",
        options: ["1", "2", "3", "4"],
        answer_index: 0,
        explain: "",
        tts_text: null,
        image_url: null,
        exam_pack: "",
        source: "seed",
        enabled: true,
        created_at: "2026-12-28T10:00:00",
      };
      const privateQ = {
        id: "q_priv_1",
        family_id: "fam_minh",
        is_shared: false,
        subject_id: "math",
        grade_group: "Lớp 4",
        topic: "Riêng",
        prompt: "Câu hỏi riêng nhà anh Minh?",
        options: ["1", "2", "3", "4"],
        answer_index: 1,
        explain: "",
        tts_text: null,
        image_url: null,
        exam_pack: "",
        source: "manual",
        enabled: true,
        created_at: "2026-12-29T10:00:00",
      };
      const list = scope === "shared" ? [sharedQ] : scope === "private" ? [privateQ] : [sharedQ, privateQ];
      return json({
        questions: list,
        total: list.length,
        shared_total: 1,
        private_total: 1,
      });
    }
    if (url.pathname === "/api/analytics/summary") {
      return json({
        days: 7,
        profiles: [],
        daily_series: [],
        total_attempts: 0,
        total_correct: 0,
        accuracy_pct: 0,
        by_subject: [],
        app_usage: [],
        weakest_topics: [],
      });
    }
    if (url.pathname === "/api/system/ai-connections") {
      return json({ connections: [], catalog: {} });
    }
    if (url.pathname === "/api/system/settings") {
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
        zalo_enabled: false,
        zalo_token_set: false,
        zalo_token_masked: "",
        zalo_chat_ids: "",
        web_push_enabled: false,
        web_push_supported: true,
        web_push_subscribers: 0,
        ai_provider: "gemini",
        ai_model: "gemini-2.5-flash",
        ai_api_key_set: true,
        ai_api_key_masked: "",
        ai_routing: aiRouting,
        ai_pool_available: true,
        tv_apk_version_code: 15,
        tv_apk_version_name: "1.4.1",
        tv_apk_available: true,
        tv_device_ip: "",
      });
    }
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("Multi-Family & Super Admin UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState({}, "", "/");
  });

  it("supports username + password login and 2-step ActivateScreen (including ?invite= URL)", async () => {
    const fetchMock = setupMultiFamilyMock({ authenticated: false });
    const user = userEvent.setup();
    const { unmount } = render(<App />);

    const userInput = await screen.findByLabelText("Tên đăng nhập hoặc email");
    expect(userInput).toHaveValue("");
    await user.type(userInput, "bo.minh");
    await user.type(screen.getByLabelText("Mật khẩu quản trị"), "secret123");
    await user.click(screen.getByRole("button", { name: "Đăng nhập" }));

    await waitFor(() => {
      const loginCall = fetchMock.mock.calls.find((c) =>
        String(c[0]).includes("/api/auth/login"),
      );
      expect(loginCall).toBeTruthy();
      expect(JSON.parse(String(loginCall?.[1]?.body))).toEqual({
        username: "bo.minh",
        password: "secret123",
      });
    });

    unmount();

    // Open with ?invite= URL -> auto opens ActivateScreen and checks code
    window.history.replaceState({}, "", "/?invite=PIPO-8K4M-92QX");
    const activateFetchMock = setupMultiFamilyMock({ authenticated: false });
    render(<App />);

    expect(await screen.findByText(/Mã hợp lệ — Gói hạn mức được cấp/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Tiếp tục bước 2/ }));
    await user.type(screen.getByLabelText("Tên gia đình"), "Nhà bạn mới");
    await user.type(screen.getByLabelText("Tên hiển thị chủ nhà"), "Bố Nam");
    await user.type(screen.getByLabelText(/Tên đăng nhập/), "bo.nam");
    await user.type(screen.getByLabelText(/Mật khẩu/), "nam123456");
    await user.click(screen.getByRole("button", { name: /Hoàn tất kích hoạt/ }));

    await waitFor(() => {
      expect(
        activateFetchMock.mock.calls.some((c) =>
          String(c[0]).includes("/api/auth/activation/complete"),
        ),
      ).toBe(true);
    });
  });

  it("enforces member RBAC by hiding owner/super-admin controls and Backup/Restore", async () => {
    setupMultiFamilyMock({ role: "member" });
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText(/Nhà anh Minh · 👩 Mẹ Lan/)).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Quản trị hệ thống/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Hệ thống/ }));
    expect(await screen.findByText(/Gói & Hạn mức — Nhà anh Minh/)).toBeInTheDocument();
    expect(screen.getByText(/Nhật ký hoạt động gia đình/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Thêm thành viên/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Thêm kết nối/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Sao lưu & Khôi phục dữ liệu/)).not.toBeInTheDocument();
  });

  it("manages family members (create, reset password) and filters audit log", async () => {
    setupMultiFamilyMock({ role: "owner" });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Hệ thống/ }));
    expect(await screen.findByText(/Thành viên quản lý gia đình/)).toBeInTheDocument();

    // Add member
    await user.click(screen.getByRole("button", { name: /Thêm thành viên/ }));
    await user.type(screen.getByLabelText("Tên hiển thị"), "Bà Ngoại");
    await user.type(screen.getByLabelText(/Tên đăng nhập/), "ba.ngoai");
    await user.click(screen.getByRole("button", { name: "Tạo tài khoản" }));
    expect(await screen.findByText("Pipo@7788")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Đã lưu lại" }));

    // Reset password for Mẹ Lan
    await user.click(screen.getByRole("button", { name: /Reset MK/ }));
    expect(await screen.findByText("Pipo@9900")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Đã lưu lại" }));

    // Audit log filter by actor
    expect(await screen.findByText(/Bố Minh duyệt xin thêm/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "👩 Mẹ Lan" }));
    await waitFor(() => {
      expect(screen.queryByText(/Bố Minh duyệt xin thêm/)).not.toBeInTheDocument();
    });
    expect(screen.getByText(/Mẹ Lan xác nhận trao/)).toBeInTheDocument();
  });

  it("supports hybrid AI routing selector and two-tier BankTab read-only shared questions", async () => {
    const fetchMock = setupMultiFamilyMock({ role: "owner" });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /Hệ thống/ }));
    const routingSelect = await screen.findByLabelText("Thứ tự ưu tiên khi gọi AI");
    await user.selectOptions(routingSelect, "pool_first");
    await waitFor(() => {
      const putCall = fetchMock.mock.calls.find(
        (c) => String(c[0]).includes("/api/family/ai-settings") && c[1]?.method === "PUT",
      );
      expect(putCall).toBeTruthy();
      expect(JSON.parse(String(putCall?.[1]?.body))).toEqual({ ai_routing: "pool_first" });
    });

    await user.click(screen.getByRole("button", { name: /Bài tập/ }));
    expect(await screen.findByText("Câu hỏi chuẩn của Pipo?")).toBeInTheDocument();
    expect(screen.getByText("Kho Pipo · Chỉ đọc")).toBeInTheDocument();

    // Shared question must have only 0 edit/delete buttons; private question has edit+delete
    expect(screen.getAllByRole("button", { name: "Xóa câu hỏi" })).toHaveLength(1);

    await user.click(screen.getByRole("tab", { name: /Kho chuẩn Pipo/ }));
    await waitFor(() => {
      expect(screen.queryByText("Câu hỏi riêng nhà anh Minh?")).not.toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Xóa câu hỏi" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /Đề riêng nhà mình/ }));
    expect(await screen.findByText("Câu hỏi riêng nhà anh Minh?")).toBeInTheDocument();
  });

  it("renders Super Admin Console switcher, creates activation codes with QR, and suspends a family", async () => {
    setupMultiFamilyMock({ role: "super_admin" });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Quản trị hệ thống/ }));
    expect(await screen.findByText("Gia đình hoạt động")).toBeInTheDocument();
    expect(screen.getByText("2 / 2")).toBeInTheDocument();

    // Suspend family
    await user.click(screen.getByRole("button", { name: /Khóa/ }));
    expect(await screen.findByRole("button", { name: /Mở lại/ })).toBeInTheDocument();

    // Create activation code -> opens share QR modal
    await user.click(screen.getByRole("button", { name: /Tạo mã kích hoạt mới/ }));
    await user.click(screen.getByRole("button", { name: "Tạo mã kích hoạt" }));
    expect(await screen.findByText("PIPO-9999-ZZZZ")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Mã QR mời kích hoạt gia đình" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Xong" }));

    // Switch back to own family view
    await user.click(screen.getByRole("tab", { name: /Nhà của tôi/ }));
    expect(await screen.findByRole("navigation", { name: "Điều hướng chính" })).toBeInTheDocument();
  });

  it("shows only Google 1-tap button and hides password inputs in Google-only mode", async () => {
    const base = setupMultiFamilyMock({ authenticated: false });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const urlStr = String(input);
        if (urlStr.includes("/api/auth/methods")) {
          return new Response(
            JSON.stringify({ google_enabled: true, password_enabled: false }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return base(input, init);
      }),
    );

    render(<App />);
    expect(await screen.findByRole("link", { name: /Tiếp tục với Google/ })).toHaveAttribute(
      "href",
      "/api/auth/google/start?intent=login",
    );
    expect(screen.queryByLabelText(/Tên đăng nhập/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Mật khẩu/)).not.toBeInTheDocument();
  });
});
