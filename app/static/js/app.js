/**
 * MAKER. — FRONTEND SHELL CLIENT (WATTS + CHATGPT 3-COLUMN WORKSPACE)
 * HMC E190 Hardware & Machining Prototyping Assistant
 *
 * Strict Directives:
 * 1. Zero LLM calls on page load (DOMContentLoaded only queries GET /health).
 * 2. Mobile-first accessible interaction, native <dialog> showModal() / close().
 * 3. Zero generic container elements generated dynamically (strictly semantic tags).
 * 4. Explicit user actions ONLY trigger POST /api/projects, /generate-steps, and /chat.
 * 5. Honest failure UI with retry capability on simulated or real 502/503/504 errors.
 */

(function () {
  "use strict";

  // Cache core DOM elements
  const connectionPill = document.getElementById("connection-pill");
  const connectionText = document.getElementById("connection-status-text");
  const navTabs = document.querySelectorAll(".nav-tab");
  const viewPanels = document.querySelectorAll(".view-panel");

  // 3-Column Layout & Drawer Controls
  const projectsSidebar = document.getElementById("projects-sidebar");
  const btnToggleSidebar = document.getElementById("btn-toggle-sidebar");
  const btnNewProject = document.getElementById("btn-new-project");
  const btnRefreshProjects = document.getElementById("btn-refresh-projects");
  const projectsHistoryList = document.getElementById("projects-history-list");
  const topbarProjectTitle = document.getElementById("topbar-project-title");

  const rightToolsDrawer = document.getElementById("right-tools-drawer");
  const btnToggleRightDrawer = document.getElementById("btn-toggle-right-drawer");
  const btnCloseRightDrawer = document.getElementById("btn-close-right-drawer");

  const welcomeHero = document.getElementById("welcome-hero");

  // Subsystems & Copilot Form
  const subsystemBtns = document.querySelectorAll(".subsystem-btn");
  const activeSubsystemBadge = document.getElementById("active-subsystem-badge");

  // Manufacturing Steps & BOM
  const stepsList = document.getElementById("steps-ordered-list");
  const bomTableBody = document.getElementById("bom-table-body");
  const bomCountBadge = document.getElementById("bom-items-count-badge");

  // Chat Section
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const btnSendChat = document.getElementById("btn-send-chat");
  const chatThreadList = document.getElementById("chat-thread-list");
  const chatStatusBadge = document.getElementById("chat-status-badge");
  const chatActionStatus = document.getElementById("chat-action-status");
  const chatProgress = document.getElementById("chat-progress");
  const chatAlertBox = document.getElementById("chat-alert-box");
  const chatAlertTitle = document.getElementById("chat-alert-title");
  const chatAlertMessage = document.getElementById("chat-alert-message");
  const btnRetryChat = document.getElementById("btn-retry-chat");

  const inventorySearch = document.getElementById("inventory-search-input");
  const facilitySelect = document.getElementById("facility-select-dropdown");

  // State
  let currentActiveStudentId = null;
  let currentProjectId = null;
  let currentProject = null;
  let currentStepOrder = 1;
  let workspaceStage = "welcome"; // "welcome" | "discovery" | "plan" | "build"
  let discoveryChatAnswers = [];
  let currentSubsystemFilter = "all";
  let cachedSteps = [];
  let chatHistory = [];
  let lastFailedChatPayload = null;
  let currentUser = null;
  // Sign-in UI is shown only when the server reports AUTH_ENABLED=true.
  let authEnabled = false;
  let googleAuthEnabled = false;
  let authMode = "login";
  let pendingResetToken = "";
  const GUEST_STASH_KEY = "wally_pending_guest_project";

  // Phase 3 Workspace Mode, Discovery, Plan Overview & Build Mode DOM Elements
  const workspaceModeNav = document.getElementById("workspace-mode-nav");
  const btnModePlan = document.getElementById("btn-mode-plan");
  const btnModeBuild = document.getElementById("btn-mode-build");

  const discoveryStage = document.getElementById("discovery-stage");
  const discoveryProjectTitle = document.getElementById("discovery-project-title");
  const discoveryVisionSummary = document.getElementById("discovery-vision-summary");
  const discoveryAlertBox = document.getElementById("discovery-alert-box");
  const discoveryAlertTitle = document.getElementById("discovery-alert-title");
  const discoveryAlertMessage = document.getElementById("discovery-alert-message");
  const btnRetryPlanGen = document.getElementById("btn-retry-plan-gen");
  const discoveryForm = document.getElementById("discovery-form");
  const discoveryQuestionsList = document.getElementById("discovery-questions-list");
  const discoveryExtraNotes = document.getElementById("discovery-extra-notes");
  const discoveryValidation = document.getElementById("discovery-validation");
  const btnGenerateFullPlan = document.getElementById("btn-generate-full-plan");

  const planOverviewSection = document.getElementById("plan-overview-section");
  const planOverviewTitle = document.getElementById("plan-overview-title");
  const planSummaryText = document.getElementById("plan-summary-text");
  const planBomSummary = document.getElementById("plan-bom-summary");
  const btnOpenBomDrawer = document.getElementById("btn-open-bom-drawer");
  const btnStartBuildMode = document.getElementById("btn-start-build-mode");
  const btnMobileStartBuild = document.getElementById("btn-mobile-start-build");
  const mobileBuildCtaRow = document.getElementById("mobile-build-cta-row");
  const btnMobileGeneratePlan = document.getElementById("btn-mobile-generate-plan");
  const btnMobileCompleteNext = document.getElementById("btn-mobile-complete-next");

  /* Mirror the build card's primary button into the sticky mobile row. */
  function syncMobileCompleteNext() {
    if (!btnMobileCompleteNext || !btnCompleteNextStep) return;
    btnMobileCompleteNext.textContent = btnCompleteNextStep.textContent;
    btnMobileCompleteNext.disabled = btnCompleteNextStep.disabled;
    btnMobileCompleteNext.hidden = workspaceStage !== "build" || btnCompleteNextStep.hidden;
  }
  const manufacturingFlowSection = document.getElementById("manufacturing-flow-section");

  const buildModeSection = document.getElementById("build-mode-section");
  const buildStepCounter = document.getElementById("build-step-counter");
  const buildProgressBar = document.getElementById("build-progress-bar");
  const btnBackToPlan = document.getElementById("btn-back-to-plan");
  const activeStepCard = document.getElementById("active-step-card");
  const activeStepNumber = document.getElementById("active-step-number");
  const activeStepFacility = document.getElementById("active-step-facility");
  const activeStepSubsystem = document.getElementById("active-step-subsystem");
  const activeStepStatusPill = document.getElementById("active-step-status-pill");
  const activeStepTitle = document.getElementById("active-step-title");
  const activeStepInstructions = document.getElementById("active-step-instructions");
  const activeStepSafety = document.getElementById("active-step-safety");
  const activeStepSafetyText = document.getElementById("active-step-safety-text");
  const activeStepFacilityText = document.getElementById("active-step-facility-text");

  // Facility-level pre-flight reminders shown on every step in that space,
  // in addition to any step-specific safety note from the plan.
  const FACILITY_SAFETY_CHECKS = {
    machine_shop:
      "Machine Shop: only run machines you're checked out on. Wear safety glasses, tie back long hair and loose sleeves, and no gloves near rotating tools.",
    wood_shop:
      "Wood Shop: only use tools you're checked out on. Wear safety glasses and hearing protection, and keep hands clear of the blade path.",
    makerspace:
      "Makerspace: confirm you're trained on this machine before starting, and never leave a running laser cutter unattended.",
    ee_stockroom:
      "Electronics: power off before rewiring, wear eye protection while soldering, and work somewhere ventilated.",
  };
  const buildCompleteBanner = document.getElementById("build-complete-banner");
  const btnPrevStep = document.getElementById("btn-prev-step");
  const btnAskAboutStep = document.getElementById("btn-ask-about-step");
  const btnCompleteNextStep = document.getElementById("btn-complete-next-step");

  // Phase 4 Block Diagram & External Reference Guides DOM Elements
  const projectBlockDiagram = document.getElementById("project-block-diagram");
  const blockDiagramCanvas = document.getElementById("block-diagram-canvas");
  const blockDiagramSourceWrap = document.getElementById("block-diagram-source-wrap");
  const blockDiagramSource = document.getElementById("block-diagram-source");
  const blockDiagramCaption = document.getElementById("block-diagram-caption");
  const planGuidesSection = document.getElementById("plan-guides-section");
  const planGuidesCountBadge = document.getElementById("plan-guides-count-badge");
  const planGuidesList = document.getElementById("plan-guides-list");
  const drawerGuidesCountBadge = document.getElementById("drawer-guides-count-badge");
  const drawerGuidesList = document.getElementById("drawer-guides-list");

  let mermaidLoaderPromise = null;
  let diagramRenderCounter = 0;
  let lastRenderedDiagramCode = "";

  // Phase 5 Forkable Multi-Path Chat State & DOM Elements
  const chatBranchNav = document.getElementById("chat-branch-nav");
  const chatBranchList = document.getElementById("chat-branch-list");
  const btnNewForkFromTip = document.getElementById("btn-new-fork-from-tip");
  const chatBranchContext = document.getElementById("chat-branch-context");
  const forkChatModal = document.getElementById("fork-chat-modal");
  const forkChatForm = document.getElementById("fork-chat-form");
  const forkModalHint = document.getElementById("fork-modal-hint");
  const forkLabelInput = document.getElementById("fork-label-input");
  const forkSubsystemSelect = document.getElementById("fork-subsystem-select");
  const forkErrorMsg = document.getElementById("fork-error-msg");
  const btnForkCancel = document.getElementById("btn-fork-cancel");
  const btnForkSubmit = document.getElementById("btn-fork-submit");

  let projectThreads = [];
  let activeThreadId = null;
  let activeThread = null;
  let pendingForkMessageId = null;

  // Phase 6 Group Projects, Ownership & Motivation Progress DOM Elements
  const projectProgressStrip = document.getElementById("project-progress-strip");
  const progressStripLabel = document.getElementById("progress-strip-label");
  const progressStripCheer = document.getElementById("progress-strip-cheer");
  const projectMotivationProgress = document.getElementById("project-motivation-progress");
  const progressSubsystemMinis = document.getElementById("progress-subsystem-minis");
  const btnOpenTeamDrawer = document.getElementById("btn-open-team-drawer");

  const buildStepScopeNav = document.getElementById("build-step-scope-nav");
  const btnScopeAllSteps = document.getElementById("btn-scope-all-steps");
  const btnScopeMySteps = document.getElementById("btn-scope-my-steps");
  const activeStepAssignmentRow = document.getElementById("active-step-assignment-row");
  const activeStepAssignee = document.getElementById("active-step-assignee");
  const activeStepAssignSelect = document.getElementById("active-step-assign-select");
  const buildMyStepsEmpty = document.getElementById("build-my-steps-empty");
  const btnResetStepScope = document.getElementById("btn-reset-step-scope");

  const drawerTeamSection = document.getElementById("drawer-team-section");
  const teamCountBadge = document.getElementById("team-count-badge");
  const teamInviteBar = document.getElementById("team-invite-bar");
  const teamInviteCode = document.getElementById("team-invite-code");
  const btnCopyInviteCode = document.getElementById("btn-copy-invite-code");
  const teamMembersList = document.getElementById("team-members-list");
  const teamInviteForm = document.getElementById("team-invite-form");
  const teamInviteEmail = document.getElementById("team-invite-email");
  const teamInviteSubsystem = document.getElementById("team-invite-subsystem");
  const btnInviteMember = document.getElementById("btn-invite-member");
  const teamJoinForm = document.getElementById("team-join-form");
  const teamJoinCodeInput = document.getElementById("team-join-code-input");
  const teamJoinSubsystem = document.getElementById("team-join-subsystem");
  const btnJoinProjectCode = document.getElementById("btn-join-project-code");
  const teamActionStatus = document.getElementById("team-action-status");

  let buildStepScope = "all";

  // Phase 7 Live HMC Shops & DigiKey BOM Lookup DOM Elements
  const btnEnrichAllDigikey = document.getElementById("btn-enrich-all-digikey");
  const digikeyActionStatus = document.getElementById("digikey-action-status");
  const btnSyncHmcShops = document.getElementById("btn-sync-hmc-shops");
  const hmcSyncStatus = document.getElementById("hmc-sync-status");
  const hmcEquipmentList = document.getElementById("hmc-equipment-list");
  const hmcEquipmentCountBadge = document.getElementById("hmc-equipment-count-badge");

  // Auth & Account DOM Elements
  const guestSaveWarning = document.getElementById("guest-save-warning");
  const guestWarningTitle = document.getElementById("guest-warning-title");
  const guestWarningCopy = document.getElementById("guest-warning-copy");
  const btnGoogleSignin = document.getElementById("btn-google-signin");
  const btnModalGoogleSignin = document.getElementById("btn-modal-google-signin");
  const authOauthDivider = document.getElementById("auth-oauth-divider");
  const btnOpenAuth = document.getElementById("btn-open-auth");
  const accountUserLabel = document.getElementById("account-user-label");
  const btnLogout = document.getElementById("btn-logout");
  const authModal = document.getElementById("auth-modal");
  const authForm = document.getElementById("auth-form");
  const authModalTitle = document.getElementById("auth-modal-title");
  const authModalHint = document.getElementById("auth-modal-hint");
  const btnAuthModeLogin = document.getElementById("btn-auth-mode-login");
  const btnAuthModeRegister = document.getElementById("btn-auth-mode-register");
  const authModeTabs = authModal?.querySelector(".auth-mode-tabs");
  const authNameGroup = document.getElementById("auth-name-group");
  const authNameInput = document.getElementById("auth-name-input");
  const authEmailGroup = document.getElementById("auth-email-group");
  const authEmailInput = document.getElementById("auth-email-input");
  const authPasswordGroup = document.getElementById("auth-password-group");
  const authPasswordLabel = document.getElementById("auth-password-label");
  const authPasswordInput = document.getElementById("auth-password-input");
  const btnAuthForgot = document.getElementById("btn-auth-forgot");
  const btnAuthBackLogin = document.getElementById("btn-auth-back-login");
  const authSuccessMsg = document.getElementById("auth-success-msg");
  const authErrorMsg = document.getElementById("auth-error-msg");
  const btnAuthCancel = document.getElementById("btn-auth-cancel");
  const btnAuthSubmit = document.getElementById("btn-auth-submit");

  // Curated Preset Projects for Left Sidebar Switching (Zero LLM calls)
  const PRESET_PROJECTS = {
    "solar-tracker": {
      title: "Dual-Axis Solar Tracker Gimbal Assembly",
      description:
        "Machined 6061-T6 aluminum yoke with ±0.05 mm bearing bores, Bridgeport keyway slotting, 3D printed PETG optical sensor shroud, and dual NEMA 17 stepper drives with TMC2209 silent step sticks.",
      steps: [
        {
          id: "01",
          step_order: 1,
          subsystem: "mechanical",
          title: "Stock Preparation & Facing on Clausing Lathe",
          instructions:
            'Chuck 2.00" 6061-T6 round bar stock into 3-jaw chuck. Face both ends flat and turn outer diameter down to 48.00 mm ± 0.05 mm over 110 mm length. Apply cutting oil and calibrate dial calipers.',
          facility: "machine_shop",
          is_completed: false,
        },
        {
          id: "02",
          step_order: 2,
          subsystem: "mechanical",
          title: "Bridgeport Mill Precision Keyway Slotting",
          instructions:
            "Clamp prepared shaft in milling vise with parallels. End mill 6.00 mm keyway slot at 1200 RPM using 4-flute solid carbide center-cutting end mill. Depth of cut 3.50 mm.",
          facility: "machine_shop",
          is_completed: false,
        },
        {
          id: "03",
          step_order: 3,
          subsystem: "assembly",
          title: "Bearing Press-Fit with Dake Arbor Press",
          instructions:
            "Clean bearing journals with isopropanol. Apply thin film of Loctite 609 retaining compound. Press dual 608-2RS ball bearings into reamed bores using hand arbor press.",
          facility: "machine_shop",
          is_completed: false,
        },
      ],
      bom_items: [
        {
          part_name: '6061-T6 Round Bar 2.0" OD',
          subsystem: "mechanical",
          quantity_needed: 1,
          source_status: "in_stock_on_campus",
          facility: "machine_shop",
        },
        {
          part_name: "TMC2209 SilentStepStick Driver",
          subsystem: "electrical",
          quantity_needed: 2,
          source_status: "in_stock_on_campus",
          facility: "ee_stockroom",
        },
        {
          part_name: "AS5600 12-Bit Magnetic Rotary Encoder",
          subsystem: "electrical",
          quantity_needed: 1,
          source_status: "external_purchase_needed",
          external_purchase_note: "DigiKey #1568-1248-ND (Lead: 2 Days)",
        },
        {
          part_name: "NEMA 17 Stepper Motor 42x40mm",
          subsystem: "electrical",
          quantity_needed: 2,
          source_status: "in_stock_on_campus",
          facility: "ee_stockroom",
        },
      ],
      assistantWelcome:
        "Loaded Dual-Axis Solar Tracker Gimbal Assembly. Ask any question below or open Parts, Team & Shop in the top-right.",
      block_diagram_mermaid:
        'flowchart LR\n  LDR["Optical Sensors"] --> MCU["Controller & AS5600"]\n  MCU --> DRV["Dual TMC2209 Drivers"]\n  DRV --> MOT["NEMA 17 Gimbal"]\n  MECH["6061-T6 Yoke & Bearings"] --> MOT',
      external_guides: [
        {
          title: "Adafruit TMC2209 Stepper Wiring & Current Tuning",
          source: "Adafruit Learn",
          url: "https://learn.adafruit.com/",
          why_helpful: "Reference for quiet stepper microstepping and Vref tuning.",
        },
        {
          title: "SparkFun Rotary & Magnetic Encoder Tutorials",
          source: "SparkFun Learn",
          url: "https://learn.sparkfun.com/",
          why_helpful: "Explains I2C magnetic encoder calibration for dual-axis gimbals.",
        },
      ],
    },
    "pendulum-cart": {
      title: "Inverted Pendulum Linear Cart",
      description:
        "Precision turned 303 stainless steel linear shaft, laser-cut Delrin carriage plate, AS5600 magnetic rotary encoder mount, and high-torque NEMA 17 belt drive.",
      steps: [
        {
          id: "101",
          step_order: 1,
          subsystem: "mechanical",
          title: "Turn 303 Stainless Linear Guide Journals on Lathe",
          instructions:
            "Mount 12.00 mm 303 stainless rod in collet chuck. Turn stepped shoulder to 10.00 mm ± 0.02 mm for linear ball bushing fit.",
          facility: "machine_shop",
          is_completed: false,
        },
        {
          id: "102",
          step_order: 2,
          subsystem: "electrical",
          title: "Solder TMC2209 Carrier & Encoder Pull-up Bus",
          instructions:
            "Populate ESP32-S3 carrier protoboard at EE Stockroom rework station. Configure I2C 4.7k pull-ups for AS5600 pendulum angle sensor.",
          facility: "ee_stockroom",
          is_completed: false,
        },
        {
          id: "103",
          step_order: 3,
          subsystem: "firmware",
          title: "Calibrate 1 kHz State-Space LQR Control Loop",
          instructions:
            "Flash timers on ESP32-S3 for 1000 Hz encoder polling and verify emergency limit-switch cutoff.",
          facility: "ee_stockroom",
          is_completed: false,
        },
      ],
      bom_items: [
        {
          part_name: "ESP32-S3 Dual-Core Xtensa MCU Board",
          subsystem: "electrical",
          quantity_needed: 1,
          source_status: "in_stock_on_campus",
          facility: "ee_stockroom",
        },
        {
          part_name: "TMC2209 SilentStepStick Driver",
          subsystem: "electrical",
          quantity_needed: 1,
          source_status: "in_stock_on_campus",
          facility: "ee_stockroom",
        },
      ],
      assistantWelcome:
        "Loaded Inverted Pendulum Linear Cart. Review the 303 Stainless Lathe turning step or ask about LQR control loop timing and belt tensioning.",
      block_diagram_mermaid:
        'flowchart LR\n  ENC["AS5600 Angle Sensor"] --> ESP["ESP32-S3 LQR Loop (1 kHz)"]\n  ESP --> TMC["TMC2209 Belt Drive"]\n  TMC --> CART["Linear Cart & Stainless Shaft"]',
      external_guides: [
        {
          title: "ESP-IDF High-Resolution Timer & Motor Control Docs",
          source: "Espressif Docs",
          url: "https://docs.espressif.com/projects/esp-idf/",
          why_helpful: "Covers 1 kHz deterministic control loop timers and MCPWM on ESP32-S3.",
        },
        {
          title: "Hackaday Control Systems & Pendulum Builds",
          source: "Hackaday",
          url: "https://hackaday.io/projects",
          why_helpful: "Real mechanical belt-tensioner and linear bearing mounting examples.",
        },
      ],
    },
    "auv-hull": {
      title: "Autonomous AUV Pressure Hull",
      description:
        "Cast acrylic pressure cylinder with dual O-ring aluminum endcaps bored on Clausing lathe, Boss Laser acrylic internal electronics tray, and anodized bulkhead pass-throughs.",
      steps: [
        {
          id: "201",
          step_order: 1,
          subsystem: "mechanical",
          title: "Boss Laser 60W Internal Acrylic Electronics Tray Cut",
          instructions:
            'Place 1/4" cast acrylic sheet on Makerspace Boss Laser bed. Set air assist ON, exhaust blower HIGH, speed 18 mm/s at 75% power.',
          facility: "makerspace",
          is_completed: false,
        },
        {
          id: "202",
          step_order: 2,
          subsystem: "mechanical",
          title: "Turn Radial O-Ring Grooves on Aluminum Endcaps",
          instructions:
            "Groove AS568-238 Buna-N O-ring gland to 3.55 mm width x 2.80 mm depth with surface finish Ra <= 0.8 um.",
          facility: "machine_shop",
          is_completed: false,
        },
        {
          id: "203",
          step_order: 3,
          subsystem: "assembly",
          title: "Vacuum Leak Test & Silicone Grease Assembly",
          instructions:
            "Apply Dow Corning 111 silicone lubricant to dual O-rings, seat acrylic hull tube, and pull -10 psi vacuum for 30 minutes.",
          facility: "makerspace",
          is_completed: false,
        },
      ],
      bom_items: [
        {
          part_name: '1/4" Cast Clear Acrylic Sheet 12"x24"',
          subsystem: "mechanical",
          quantity_needed: 2,
          source_status: "in_stock_on_campus",
          facility: "makerspace",
        },
        {
          part_name: "BlueRobotics WetLink Penetrator M10",
          subsystem: "assembly",
          quantity_needed: 4,
          source_status: "external_purchase_needed",
          external_purchase_note: "BlueRobotics #WLP-M10 (Lead: 3 Days)",
        },
      ],
      assistantWelcome:
        "Loaded Autonomous AUV Pressure Hull.",
      block_diagram_mermaid:
        'flowchart TD\n  TRAY["Laser-Cut Acrylic Tray"] --> HULL["Cast Acrylic Pressure Tube"]\n  CAP["Lathe O-Ring Aluminum Endcaps"] --> HULL\n  HULL --> TEST["-10 psi Vacuum Seal Test"]',
      external_guides: [
        {
          title: "BlueRobotics Watertight Enclosure & O-Ring Design Guides",
          source: "BlueRobotics Learn",
          url: "https://bluerobotics.com/learn/",
          why_helpful: "Standard tolerances for radial AS568 O-ring glands and vacuum testing.",
        },
        {
          title: "Instructables Acrylic Laser Fabrication Guides",
          source: "Instructables",
          url: "https://www.instructables.com/workshop/",
          why_helpful: "Tips for acrylic kerf compensation and cracking prevention.",
        },
      ],
    },
  };

  function escapeHtml(str) {
    if (typeof str !== "string") return str == null ? "" : String(str);
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function formatTime() {
    const d = new Date();
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  /* ==========================================================================
     1. ZERO-LLM HEALTH CHECK ON PAGE LOAD
     ========================================================================== */
  async function checkBackendHealth() {
    if (!connectionPill || !connectionText) return;

    try {
      const response = await fetch("/health", {
        method: "GET",
        headers: { Accept: "application/json" },
      });

      if (response.ok) {
        connectionPill.classList.remove("status-standby", "status-offline");
        connectionPill.classList.add("status-online");
        connectionText.textContent = "ONLINE • POSTGRES OK";
      } else {
        connectionPill.classList.remove("status-standby", "status-online");
        connectionPill.classList.add("status-offline");
        connectionText.textContent = "OFFLINE • STANDALONE";
      }
    } catch (err) {
      connectionPill.classList.remove("status-standby", "status-online");
      connectionPill.classList.add("status-offline");
      connectionText.textContent = "OFFLINE • STANDALONE";
    }
  }

  /* ==========================================================================
     2. 3-COLUMN SIDEBARS & RIGHT DRAWER TOGGLES
     ========================================================================== */
  function setRightDrawerOpen(isOpen) {
    if (!rightToolsDrawer) return;
    rightToolsDrawer.classList.toggle("is-collapsed", !isOpen);
    if (btnToggleRightDrawer) {
      btnToggleRightDrawer.setAttribute("aria-expanded", isOpen ? "true" : "false");
    }
  }

  btnToggleRightDrawer?.addEventListener("click", () => {
    const isCurrentlyCollapsed = rightToolsDrawer?.classList.contains("is-collapsed");
    setRightDrawerOpen(Boolean(isCurrentlyCollapsed));
  });

  btnCloseRightDrawer?.addEventListener("click", () => {
    setRightDrawerOpen(false);
  });

  function setSidebarOpen(isOpen) {
    if (!projectsSidebar) return;
    projectsSidebar.classList.toggle("is-collapsed", !isOpen);
    btnToggleSidebar?.setAttribute("aria-expanded", isOpen ? "true" : "false");
  }

  function closeSidebarOnMobile() {
    if (window.innerWidth < 960) {
      setSidebarOpen(false);
    }
  }

  // Collapse left sidebar by default on phone/tablet screens
  if (window.innerWidth < 960) {
    setSidebarOpen(false);
  }

  btnToggleSidebar?.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!projectsSidebar) return;
    const isCurrentlyCollapsed = projectsSidebar.classList.contains("is-collapsed");
    setSidebarOpen(Boolean(isCurrentlyCollapsed));
  });

  // Tapping the main workspace on mobile closes an open sidebar drawer
  document.getElementById("main-content")?.addEventListener("click", () => {
    if (window.innerWidth < 960 && projectsSidebar && !projectsSidebar.classList.contains("is-collapsed")) {
      setSidebarOpen(false);
    }
  });

  btnNewProject?.addEventListener("click", closeSidebarOnMobile);
  projectsHistoryList?.addEventListener("click", (e) => {
    if (e.target.closest("button, a, li")) {
      closeSidebarOnMobile();
    }
  });

  /* ==========================================================================
     3. LEFT SIDEBAR PROJECTS LIST & SELECTION
     ========================================================================== */
  function markActiveProjectInSidebar(selectorAttr, selectorVal) {
    if (!projectsHistoryList) return;
    const items = projectsHistoryList.querySelectorAll(".project-nav-item");
    items.forEach((li) => {
      const matches = li.getAttribute(selectorAttr) === String(selectorVal);
      li.classList.toggle("active", matches);
    });
  }

  function loadPresetProject(presetKey) {
    const preset = PRESET_PROJECTS[presetKey];
    if (!preset) return;

    currentProjectId = null;
    currentProject = {
      id: null,
      isPreset: true,
      title: preset.title,
      description: preset.description,
      plan_summary: preset.description,
      steps: preset.steps,
      bom_items: preset.bom_items,
      block_diagram_mermaid: preset.block_diagram_mermaid || null,
      external_guides: preset.external_guides || [],
      current_step_order: 1,
    };
    currentStepOrder = 1;
    discoveryChatAnswers = [];
    buildStepScope = "all";
    markActiveProjectInSidebar("data-project-preset", presetKey);

    if (topbarProjectTitle) topbarProjectTitle.textContent = preset.title;

    renderGeneratedSteps(preset.steps);
    renderBOMTable(preset.bom_items);
    renderPlanOverview(currentProject);
    renderTeamPanel(null);
    setWorkspaceStage("plan");
    renderMotivationProgress();
    renderAccountPanel();
    resetChatBranchesUI();

    chatHistory = [];
    if (chatThreadList) {
      chatThreadList.innerHTML = "";
      appendChatMessage("model", preset.assistantWelcome);
    }
  }

  async function loadDatabaseProject(projectId) {
    try {
      const res = await fetch(`/api/projects/${projectId}`, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!res.ok) return;
      const proj = await res.json();
      currentProjectId = proj.id;
      currentProject = proj;
      cachedSteps = proj.steps || [];
      currentStepOrder = proj.current_step_order || 1;
      discoveryChatAnswers = [];
      buildStepScope = "all";
      btnScopeAllSteps?.classList.add("active");
      btnScopeAllSteps?.setAttribute("aria-pressed", "true");
      btnScopeMySteps?.classList.remove("active");
      btnScopeMySteps?.setAttribute("aria-pressed", "false");
      markActiveProjectInSidebar("data-project-id", String(proj.id));

      if (topbarProjectTitle) topbarProjectTitle.textContent = proj.title;

      renderBOMTable(proj.bom_items || []);
      renderTeamPanel(proj);

      if (cachedSteps.length > 0) {
        renderGeneratedSteps(cachedSteps);
        renderPlanOverview(proj);
        setWorkspaceStage("plan");
      } else {
        if (discoveryProjectTitle) discoveryProjectTitle.textContent = proj.title;
        if (discoveryVisionSummary) {
          discoveryVisionSummary.textContent = proj.plan_summary || proj.description || "";
        }
        renderDiscoveryQuestions([]);
        if (discoveryExtraNotes) discoveryExtraNotes.value = proj.discovery_notes || "";
        hideDiscoveryError();
        setWorkspaceStage("discovery");
      }

      renderMotivationProgress();
      await loadProjectThreads(proj.id);
    } catch (err) {
      console.warn("Could not load project:", err);
    }
  }

  function upsertProjectInSidebar(project) {
    if (!projectsHistoryList || !project || !project.id) return;
    let existing = projectsHistoryList.querySelector(
      `.project-nav-item[data-project-id="${project.id}"]`
    );
    const stepCount = Array.isArray(project.steps) ? project.steps.length : 0;

    if (!existing) {
      existing = document.createElement("li");
      existing.className = "project-nav-item";
      existing.setAttribute("data-project-id", String(project.id));
      projectsHistoryList.prepend(existing);
    }

    existing.innerHTML = `
      <button type="button" class="project-select-btn" data-db-project-id="${escapeHtml(String(project.id))}">
        <span class="project-item-title">${escapeHtml(project.title)}</span>
        <span class="project-item-meta">${
          stepCount > 0
            ? `<kbd>${stepCount} STEPS</kbd> &bull; PLAN READY`
            : `<kbd>DRAFT</kbd> &bull; QUESTIONS PENDING`
        }</span>
      </button>
    `;

    markActiveProjectInSidebar("data-project-id", String(project.id));
  }

  projectsHistoryList?.addEventListener("click", (e) => {
    const btn = e.target.closest(".project-select-btn");
    if (!btn) return;

    const presetKey = btn.dataset.presetKey;
    const dbProjectId = btn.dataset.dbProjectId;
    if (presetKey) {
      loadPresetProject(presetKey);
    } else if (dbProjectId) {
      loadDatabaseProject(dbProjectId);
    }
  });

  /* --------------------------------------------------------------------------
     Welcome starters: idea chips pre-fill the prompt (never auto-send, so the
     LLM is only called on an explicit submit); sample-plan chips open presets.
     -------------------------------------------------------------------------- */
  welcomeHero?.addEventListener("click", (e) => {
    const ideaBtn = e.target.closest(".idea-chip");
    if (ideaBtn && chatInput) {
      chatInput.value = ideaBtn.dataset.idea || "";
      chatInput.dispatchEvent(new Event("input", { bubbles: true }));
      chatInput.focus();
      if (chatActionStatus) {
        chatActionStatus.textContent = "Edit the idea if you like, then press Enter or the send button.";
      }
      return;
    }
    const presetBtn = e.target.closest(".starter-chip[data-preset-key]");
    if (presetBtn) {
      loadPresetProject(presetBtn.dataset.presetKey);
    }
  });

  /* Chat section only appears once there is something in it (a message,
     a loader, or an error), so the welcome screen isn't duplicated. */
  const copilotChatSection = document.getElementById("copilot-chat-section");
  function syncChatSectionVisibility() {
    if (!copilotChatSection) return;
    const hasMessages = !!chatThreadList && chatThreadList.children.length > 0;
    const hasError = !!chatAlertBox && !chatAlertBox.hasAttribute("hidden");
    copilotChatSection.hidden = !(hasMessages || hasError);
  }
  if (copilotChatSection) {
    const chatObserver = new MutationObserver(syncChatSectionVisibility);
    if (chatThreadList) chatObserver.observe(chatThreadList, { childList: true });
    if (chatAlertBox) chatObserver.observe(chatAlertBox, { attributes: true, attributeFilter: ["hidden"] });
    syncChatSectionVisibility();
  }

  btnNewProject?.addEventListener("click", () => {
    currentProjectId = null;
    currentProject = null;
    cachedSteps = [];
    currentStepOrder = 1;
    buildStepScope = "all";
    btnScopeAllSteps?.classList.add("active");
    btnScopeAllSteps?.setAttribute("aria-pressed", "true");
    btnScopeMySteps?.classList.remove("active");
    btnScopeMySteps?.setAttribute("aria-pressed", "false");
    discoveryChatAnswers = [];
    chatHistory = [];
    lastRenderedDiagramCode = "";
    resetChatBranchesUI();
    renderTeamPanel(null);
    renderBOMTable([]);
    hideChatError();
    if (chatThreadList) chatThreadList.innerHTML = "";
    if (stepsList) stepsList.innerHTML = "";
    if (discoveryQuestionsList) discoveryQuestionsList.innerHTML = "";
    if (discoveryExtraNotes) discoveryExtraNotes.value = "";
    if (blockDiagramCanvas) blockDiagramCanvas.innerHTML = "";
    projectBlockDiagram?.setAttribute("hidden", "");
    planGuidesSection?.setAttribute("hidden", "");
    renderExternalGuides([]);
    markActiveProjectInSidebar("data-project-id", "__none__");
    if (topbarProjectTitle) topbarProjectTitle.textContent = "New Hardware Prototype";
    setWorkspaceStage("welcome");
    renderMotivationProgress();
    renderAccountPanel();
    if (chatInput) {
      chatInput.value = "";
      chatInput.focus();
    }
  });

  btnRefreshProjects?.addEventListener("click", async () => {
    if (!currentUser) {
      if (authEnabled) {
        openAuthModal("login", "Sign in to sync your private projects.");
      }
      return;
    }
    await syncMyProjects();
  });

  /* ==========================================================================
     4. TAB NAVIGATION SYSTEM (INSIDE RIGHT DRAWER)
     ========================================================================== */
  function switchTab(targetTabId) {
    setRightDrawerOpen(true);

    navTabs.forEach((tab) => {
      const isTarget = tab.dataset.tab === targetTabId;
      tab.classList.toggle("active", isTarget);
      tab.setAttribute("aria-selected", isTarget ? "true" : "false");
      tab.tabIndex = isTarget ? 0 : -1;
    });

    viewPanels.forEach((panel) => {
      if (panel.id === targetTabId) {
        panel.removeAttribute("hidden");
        panel.classList.add("active");
      } else {
        panel.setAttribute("hidden", "until-found");
        panel.classList.remove("active");
      }
    });

    if (targetTabId === "tab-stockroom") {
      loadInventoryItems();
      loadHMCEquipment();
    }
  }

  navTabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => {
      const targetId = tab.dataset.tab;
      switchTab(targetId);
    });
    // WAI-ARIA tabs pattern: arrows/Home/End move between tabs.
    tab.addEventListener("keydown", (e) => {
      const tabs = Array.from(navTabs);
      let next = null;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") next = tabs[(idx + 1) % tabs.length];
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = tabs[(idx - 1 + tabs.length) % tabs.length];
      else if (e.key === "Home") next = tabs[0];
      else if (e.key === "End") next = tabs[tabs.length - 1];
      if (!next) return;
      e.preventDefault();
      switchTab(next.dataset.tab);
      next.focus();
    });
  });

  /* ==========================================================================
     6. USER MANAGEMENT & AUTHENTICATION (GOOGLE OAUTH + GUEST MODE)
     ========================================================================== */
  function hasUnsavedGuestProject() {
    return (
      !currentUser &&
      !currentProjectId &&
      Boolean(currentProject) &&
      !currentProject.isPreset &&
      Array.isArray(cachedSteps) &&
      cachedSteps.length > 0
    );
  }

  function stashGuestProjectForAuth() {
    try {
      if (!hasUnsavedGuestProject()) return;
      const payload = {
        title: currentProject.title || "Hardware Prototype",
        description: currentProject.description || currentProject.title || "",
        plan_summary: currentProject.plan_summary || null,
        discovery_notes: currentProject.discovery_notes || null,
        block_diagram_mermaid: currentProject.block_diagram_mermaid || null,
        external_guides: Array.isArray(currentProject.external_guides)
          ? currentProject.external_guides
          : [],
        current_step_order: currentStepOrder || 1,
        steps: cachedSteps.map((s) => ({
          step_order: s.step_order || 1,
          subsystem: s.subsystem || "assembly",
          title: s.title || "",
          instructions: s.instructions || "",
          facility: s.facility || null,
          safety_level: s.safety_level || "normal",
          requires_steward_signoff: Boolean(s.requires_steward_signoff),
          safety_notes: s.safety_notes || null,
          is_completed: Boolean(s.is_completed),
        })),
        bom_items: Array.isArray(currentProject.bom_items) ? currentProject.bom_items : [],
      };
      sessionStorage.setItem(GUEST_STASH_KEY, JSON.stringify(payload));
    } catch (_) {
      // sessionStorage unavailable
    }
  }

  async function savePendingGuestProjectIfAny() {
    if (!currentUser) return false;
    let payload = null;
    try {
      const raw = sessionStorage.getItem(GUEST_STASH_KEY);
      if (raw) {
        payload = JSON.parse(raw);
      }
    } catch (_) {
      payload = null;
    }

    if (!payload && currentProject && !currentProject.isPreset && !currentProjectId && Array.isArray(cachedSteps) && cachedSteps.length > 0) {
      payload = {
        title: currentProject.title || "Hardware Prototype",
        description: currentProject.description || currentProject.title || "",
        plan_summary: currentProject.plan_summary || null,
        discovery_notes: currentProject.discovery_notes || null,
        block_diagram_mermaid: currentProject.block_diagram_mermaid || null,
        external_guides: Array.isArray(currentProject.external_guides)
          ? currentProject.external_guides
          : [],
        current_step_order: currentStepOrder || 1,
        steps: cachedSteps,
        bom_items: Array.isArray(currentProject.bom_items) ? currentProject.bom_items : [],
      };
    }

    if (!payload) return false;
    try {
      sessionStorage.removeItem(GUEST_STASH_KEY);
    } catch (_) {}

    try {
      const res = await fetch("/api/projects/save-guest", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(payload),
      });
      if (!res.ok) return false;
      const savedProj = await res.json();
      applyUpdatedProjectData(savedProj);
      setWorkspaceStage("plan");
      await loadProjectThreads(savedProj.id);
      if (typeof showToast === "function") {
        showToast("Saved your build privately to your account!");
      }
      return true;
    } catch (err) {
      console.warn("Could not save guest build:", err);
      return false;
    }
  }

  function renderAccountPanel() {
    const accountPanel = document.getElementById("account-panel");
    if (!authEnabled) {
      accountPanel?.setAttribute("hidden", "");
      guestSaveWarning?.setAttribute("hidden", "");
      btnGoogleSignin?.setAttribute("hidden", "");
      btnModalGoogleSignin?.setAttribute("hidden", "");
      authOauthDivider?.setAttribute("hidden", "");
      return;
    }
    accountPanel?.removeAttribute("hidden");
    if (currentUser) {
      guestSaveWarning?.setAttribute("hidden", "");
      btnGoogleSignin?.setAttribute("hidden", "");
      btnOpenAuth?.setAttribute("hidden", "");
      if (accountUserLabel) {
        accountUserLabel.textContent = `Signed in as ${currentUser.name} (${currentUser.email})`;
        accountUserLabel.removeAttribute("hidden");
      }
      btnLogout?.removeAttribute("hidden");
    } else {
      const unsaved = hasUnsavedGuestProject();
      if (guestSaveWarning) {
        guestSaveWarning.classList.toggle("has-unsaved", unsaved);
        guestSaveWarning.removeAttribute("hidden");
      }
      if (guestWarningTitle) {
        guestWarningTitle.textContent = unsaved
          ? "Unsaved build — sign in to save"
          : "Not signed in — builds won't save";
      }
      if (guestWarningCopy) {
        guestWarningCopy.textContent = unsaved
          ? "Your current plan is only in this tab. Sign in to save it privately & invite teammates."
          : "Explore freely as a guest, or sign in with Google to save projects privately.";
      }
      if (googleAuthEnabled) {
        btnGoogleSignin?.removeAttribute("hidden");
        btnModalGoogleSignin?.removeAttribute("hidden");
        authOauthDivider?.removeAttribute("hidden");
        if (btnOpenAuth) btnOpenAuth.textContent = "Sign in with email";
      } else {
        btnGoogleSignin?.setAttribute("hidden", "");
        btnModalGoogleSignin?.setAttribute("hidden", "");
        authOauthDivider?.setAttribute("hidden", "");
        if (btnOpenAuth) btnOpenAuth.textContent = "Sign In / Create Account";
      }
      btnOpenAuth?.removeAttribute("hidden");
      if (accountUserLabel) {
        accountUserLabel.textContent = "";
        accountUserLabel.setAttribute("hidden", "");
      }
      btnLogout?.setAttribute("hidden", "");
    }
  }

  function showAuthError(message) {
    if (!authErrorMsg) return;
    clearAuthSuccess();
    authErrorMsg.textContent = message;
    authErrorMsg.removeAttribute("hidden");
  }

  function clearAuthError() {
    if (!authErrorMsg) return;
    authErrorMsg.textContent = "";
    authErrorMsg.setAttribute("hidden", "");
  }

  function showAuthSuccess(message) {
    if (!authSuccessMsg) return;
    clearAuthError();
    authSuccessMsg.textContent = message;
    authSuccessMsg.removeAttribute("hidden");
  }

  function clearAuthSuccess() {
    if (!authSuccessMsg) return;
    authSuccessMsg.textContent = "";
    authSuccessMsg.setAttribute("hidden", "");
  }

  function setAuthMode(mode) {
    if (mode === "register" || mode === "forgot" || mode === "reset") {
      authMode = mode;
    } else {
      authMode = "login";
    }
    clearAuthError();
    clearAuthSuccess();

    if (authMode === "forgot") {
      authModeTabs?.setAttribute("hidden", "");
      authNameGroup?.setAttribute("hidden", "");
      authEmailGroup?.removeAttribute("hidden");
      authPasswordGroup?.setAttribute("hidden", "");
      btnAuthForgot?.setAttribute("hidden", "");
      btnAuthBackLogin?.removeAttribute("hidden");
      if (authNameInput) authNameInput.required = false;
      if (authEmailInput) authEmailInput.required = true;
      if (authPasswordInput) authPasswordInput.required = false;
      if (authModalTitle) authModalTitle.textContent = "Reset Your Password";
      if (authModalHint) {
        authModalHint.textContent =
          "Enter your email to get a 15-minute reset link — or click Continue with Google above for Gmail / @g.hmc.edu accounts.";
      }
      if (btnAuthSubmit) btnAuthSubmit.textContent = "Send Reset Link";
    } else if (authMode === "reset") {
      authModeTabs?.setAttribute("hidden", "");
      authNameGroup?.setAttribute("hidden", "");
      authEmailGroup?.setAttribute("hidden", "");
      authPasswordGroup?.removeAttribute("hidden");
      btnAuthForgot?.setAttribute("hidden", "");
      btnAuthBackLogin?.removeAttribute("hidden");
      if (authNameInput) authNameInput.required = false;
      if (authEmailInput) authEmailInput.required = false;
      if (authPasswordLabel) authPasswordLabel.textContent = "New Password";
      if (authPasswordInput) {
        authPasswordInput.required = true;
        authPasswordInput.autocomplete = "new-password";
        authPasswordInput.value = "";
      }
      if (authModalTitle) authModalTitle.textContent = "Set a New Password";
      if (authModalHint) {
        authModalHint.textContent = "Choose a new password (at least 6 characters) to sign straight back in.";
      }
      if (btnAuthSubmit) btnAuthSubmit.textContent = "Update Password & Sign In";
    } else if (authMode === "register") {
      authModeTabs?.removeAttribute("hidden");
      btnAuthModeRegister?.classList.add("active");
      btnAuthModeRegister?.setAttribute("aria-pressed", "true");
      btnAuthModeLogin?.classList.remove("active");
      btnAuthModeLogin?.setAttribute("aria-pressed", "false");
      authNameGroup?.removeAttribute("hidden");
      authEmailGroup?.removeAttribute("hidden");
      authPasswordGroup?.removeAttribute("hidden");
      btnAuthForgot?.setAttribute("hidden", "");
      btnAuthBackLogin?.setAttribute("hidden", "");
      if (authNameInput) authNameInput.required = true;
      if (authEmailInput) authEmailInput.required = true;
      if (authPasswordLabel) authPasswordLabel.textContent = "Password";
      if (authPasswordInput) {
        authPasswordInput.required = true;
        authPasswordInput.autocomplete = "new-password";
      }
      if (authModalTitle) authModalTitle.textContent = "Create Your Wally Account";
      if (btnAuthSubmit) btnAuthSubmit.textContent = "Create Account";
    } else {
      authModeTabs?.removeAttribute("hidden");
      btnAuthModeLogin?.classList.add("active");
      btnAuthModeLogin?.setAttribute("aria-pressed", "true");
      btnAuthModeRegister?.classList.remove("active");
      btnAuthModeRegister?.setAttribute("aria-pressed", "false");
      authNameGroup?.setAttribute("hidden", "");
      authEmailGroup?.removeAttribute("hidden");
      authPasswordGroup?.removeAttribute("hidden");
      btnAuthForgot?.removeAttribute("hidden");
      btnAuthBackLogin?.setAttribute("hidden", "");
      if (authNameInput) {
        authNameInput.required = false;
        authNameInput.value = "";
      }
      if (authEmailInput) authEmailInput.required = true;
      if (authPasswordLabel) authPasswordLabel.textContent = "Password";
      if (authPasswordInput) {
        authPasswordInput.required = true;
        authPasswordInput.autocomplete = "current-password";
      }
      if (authModalTitle) authModalTitle.textContent = "Sign In to Wally";
      if (btnAuthSubmit) btnAuthSubmit.textContent = "Sign In";
    }
  }

  function openAuthModal(mode = "login", hintMessage = "") {
    stashGuestProjectForAuth();
    setAuthMode(mode);
    if (authModalHint && hintMessage) {
      authModalHint.textContent = hintMessage;
    } else if (authModalHint && (mode === "login" || mode === "register")) {
      authModalHint.textContent = "Keep your build plans and chats private.";
    }
    clearAuthError();
    clearAuthSuccess();
    if (authModal && typeof authModal.showModal === "function") {
      if (!authModal.open) authModal.showModal();
    } else {
      authModal?.setAttribute("open", "");
    }
  }

  function closeAuthModal() {
    if (authModal && typeof authModal.close === "function" && authModal.open) {
      authModal.close();
    } else {
      authModal?.removeAttribute("open");
    }
    authForm?.reset();
    clearAuthError();
    clearAuthSuccess();
    pendingResetToken = "";
  }

  async function syncMyProjects() {
    const historyEl =
      typeof projectsHistoryList !== "undefined"
        ? projectsHistoryList
        : document.getElementById("projects-history-list");

    if (!currentUser) {
      if (historyEl) historyEl.innerHTML = "";
      return;
    }

    try {
      const res = await fetch("/api/projects?mine=true", {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (res.status === 401) {
        currentUser = null;
        currentActiveStudentId = null;
        renderAccountPanel();
        if (historyEl) historyEl.innerHTML = "";
        return;
      }
      if (!res.ok) return;
      const list = await res.json();
      if (historyEl) historyEl.innerHTML = "";
      if (Array.isArray(list)) {
        // API returns newest first and upsert prepends, so insert oldest first.
        [...list].reverse().forEach((p) => upsertProjectInSidebar(p));
      }
    } catch (err) {
      console.warn("Could not sync private projects:", err);
    }
  }

  function handleAuthQueryFeedback() {
    try {
      const params = new URLSearchParams(window.location.search);
      const authError = params.get("auth_error");
      const signedIn = params.get("signed_in");
      const resetToken = params.get("reset_token");
      if (!authError && !signedIn && !resetToken) return;
      if (authError && typeof showToast === "function") {
        const msg =
          authError === "google_cancelled"
            ? "Google sign-in was cancelled."
            : "Google sign-in could not be completed. Please try again.";
        showToast(msg, { isError: true });
      }
      window.history.replaceState({}, "", window.location.pathname);
      if (resetToken) {
        pendingResetToken = resetToken;
        openAuthModal("reset", "Choose a new password (at least 6 characters) to sign straight back in.");
      }
    } catch (_) {}
  }

  async function loadCurrentUser() {
    handleAuthQueryFeedback();
    try {
      const [meRes, provRes] = await Promise.all([
        fetch("/api/auth/me", { headers: { Accept: "application/json" }, credentials: "same-origin" }),
        fetch("/api/auth/providers", { headers: { Accept: "application/json" }, credentials: "same-origin" }).catch(() => null),
      ]);
      if (provRes && provRes.ok) {
        const provData = await provRes.json().catch(() => ({}));
        googleAuthEnabled = Boolean(provData?.google_enabled);
      }
      if (!meRes.ok) {
        currentUser = null;
        currentActiveStudentId = null;
        renderAccountPanel();
        return;
      }
      const status = await meRes.json();
      authEnabled = status?.auth_enabled !== false;
      if (status?.authenticated && status.user) {
        currentUser = status.user;
        currentActiveStudentId = status.user.id;
        renderAccountPanel();
        await savePendingGuestProjectIfAny();
        await syncMyProjects();
      } else {
        currentUser = null;
        currentActiveStudentId = null;
        renderAccountPanel();
        const historyEl =
          typeof projectsHistoryList !== "undefined"
            ? projectsHistoryList
            : document.getElementById("projects-history-list");
        if (historyEl) historyEl.innerHTML = "";
      }
    } catch (err) {
      console.warn("Could not check current user session:", err);
      renderAccountPanel();
    }
  }

  btnGoogleSignin?.addEventListener("click", stashGuestProjectForAuth);
  btnModalGoogleSignin?.addEventListener("click", stashGuestProjectForAuth);
  btnOpenAuth?.addEventListener("click", () => openAuthModal("login"));
  btnAuthCancel?.addEventListener("click", () => closeAuthModal());
  btnAuthModeLogin?.addEventListener("click", () => setAuthMode("login"));
  btnAuthModeRegister?.addEventListener("click", () => setAuthMode("register"));
  btnAuthForgot?.addEventListener("click", () => setAuthMode("forgot"));
  btnAuthBackLogin?.addEventListener("click", () => setAuthMode("login"));

  authForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAuthError();
    clearAuthSuccess();

    const email = authEmailInput?.value?.trim() || "";
    const password = authPasswordInput?.value || "";
    const name = authNameInput?.value?.trim() || "";

    if (authMode === "forgot") {
      if (!email) {
        showAuthError("Please enter your account email address.");
        return;
      }
      if (btnAuthSubmit) btnAuthSubmit.disabled = true;
      try {
        const res = await fetch("/api/auth/forgot-password", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ email }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          showAuthError(data?.message || data?.detail || "Could not send password reset email.");
          return;
        }
        showAuthSuccess(
          data?.message || "If an account exists for that email, a password reset link has been sent."
        );
      } catch (err) {
        showAuthError("Could not reach the server. Please try again.");
      } finally {
        if (btnAuthSubmit) btnAuthSubmit.disabled = false;
      }
      return;
    }

    if (authMode === "reset") {
      if (!pendingResetToken) {
        showAuthError("Reset link is missing or invalid. Please request a new reset link.");
        return;
      }
      if (!password || password.length < 6) {
        showAuthError("Please choose a new password of at least 6 characters.");
        return;
      }
      if (btnAuthSubmit) btnAuthSubmit.disabled = true;
      try {
        const res = await fetch("/api/auth/reset-password", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ token: pendingResetToken, new_password: password }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          showAuthError(data?.detail || data?.message || "Reset link is invalid or expired.");
          return;
        }
        pendingResetToken = "";
        currentUser = data;
        currentActiveStudentId = data.id;
        closeAuthModal();
        renderAccountPanel();
        await savePendingGuestProjectIfAny();
        await syncMyProjects();
        if (typeof showToast === "function") {
          showToast("Password updated — you're signed in!");
        }
      } catch (err) {
        showAuthError("Could not reach the server. Please try again.");
      } finally {
        if (btnAuthSubmit) btnAuthSubmit.disabled = false;
      }
      return;
    }

    if (!email || !password) {
      showAuthError("Please enter both email and password.");
      return;
    }
    if (authMode === "register" && !name) {
      showAuthError("Please enter your name.");
      return;
    }

    const endpoint = authMode === "register" ? "/api/auth/register" : "/api/auth/login";
    const payload =
      authMode === "register"
        ? { name, email, password, role: "student" }
        : { email, password };

    if (btnAuthSubmit) btnAuthSubmit.disabled = true;
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify(payload),
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showAuthError(data?.detail || "Authentication failed. Please check your credentials.");
        return;
      }

      currentUser = data;
      currentActiveStudentId = data.id;
      closeAuthModal();
      renderAccountPanel();
      await savePendingGuestProjectIfAny();
      await syncMyProjects();
    } catch (err) {
      console.error("Authentication request failed:", err);
      showAuthError("Could not reach the server. Please try again.");
    } finally {
      if (btnAuthSubmit) btnAuthSubmit.disabled = false;
    }
  });

  btnLogout?.addEventListener("click", async () => {
    try {
      await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
      });
    } catch (err) {
      console.warn("Logout request failed:", err);
    }

    currentUser = null;
    currentActiveStudentId = null;
    currentProjectId = null;
    currentProject = null;
    currentStepOrder = 1;
    buildStepScope = "all";
    try {
      sessionStorage.removeItem(GUEST_STASH_KEY);
    } catch (_) {}
    btnScopeAllSteps?.classList.add("active");
    btnScopeAllSteps?.setAttribute("aria-pressed", "true");
    btnScopeMySteps?.classList.remove("active");
    btnScopeMySteps?.setAttribute("aria-pressed", "false");
    discoveryChatAnswers = [];
    cachedSteps = [];
    chatHistory = [];
    lastFailedChatPayload = null;
    lastRenderedDiagramCode = "";
    resetChatBranchesUI();
    renderTeamPanel(null);

    const historyEl =
      typeof projectsHistoryList !== "undefined"
        ? projectsHistoryList
        : document.getElementById("projects-history-list");
    if (historyEl) historyEl.innerHTML = "";
    if (stepsList) stepsList.innerHTML = "";
    if (discoveryQuestionsList) discoveryQuestionsList.innerHTML = "";
    if (discoveryExtraNotes) discoveryExtraNotes.value = "";
    if (blockDiagramCanvas) blockDiagramCanvas.innerHTML = "";
    projectBlockDiagram?.setAttribute("hidden", "");
    planGuidesSection?.setAttribute("hidden", "");
    renderExternalGuides([]);

    markActiveProjectInSidebar("data-project-id", "__none__");
    if (topbarProjectTitle) topbarProjectTitle.textContent = "New Hardware Prototype";
    setWorkspaceStage("welcome");
    renderAccountPanel();
  });

  async function ensureStudentUser() {
    if (currentUser && currentUser.id) {
      currentActiveStudentId = currentUser.id;
      return currentUser.id;
    }

    openAuthModal("login", "Sign in or create a free account to save your build plan.");
    return null;
  }

  /* ==========================================================================
     7. SUBSYSTEM SWITCHING (FILTERS CENTER MANUFACTURING STEPS)
     ========================================================================== */
  function filterStepsBySubsystem(subsystemKey) {
    currentSubsystemFilter = (subsystemKey || "all").toLowerCase();

    subsystemBtns.forEach((btn) => {
      const match = (btn.dataset.subsystem || "").toLowerCase() === currentSubsystemFilter;
      btn.classList.toggle("active", match);
      btn.setAttribute("aria-pressed", match ? "true" : "false");
    });

    if (!stepsList) return;

    const cards = stepsList.querySelectorAll(".step-card:not(.step-empty-subsystem)");
    let visibleCount = 0;

    cards.forEach((card) => {
      const cardSub = (card.dataset.subsystem || "").toLowerCase();
      if (currentSubsystemFilter === "all" || cardSub === currentSubsystemFilter) {
        card.style.display = "";
        visibleCount++;
      } else {
        card.style.display = "none";
      }
    });

    const existingEmpty = stepsList.querySelector(".step-empty-subsystem");
    if (existingEmpty) {
      existingEmpty.remove();
    }

    if (activeSubsystemBadge) {
      activeSubsystemBadge.textContent =
        currentSubsystemFilter === "all"
          ? `ALL ${cards.length} STEPS`
          : `${visibleCount} OF ${cards.length} STEPS`;
    }

    if (visibleCount === 0 && cards.length > 0) {
      const emptyLi = document.createElement("li");
      emptyLi.className = "step-card step-empty-subsystem";
      emptyLi.innerHTML = `<article class="step-article"><p class="step-instruction">No ${escapeHtml(formatLabel(currentSubsystemFilter).toLowerCase())} steps in this plan. Choose another filter or All.</p></article>`;
      stepsList.appendChild(emptyLi);
    }
  }

  subsystemBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      filterStepsBySubsystem(btn.dataset.subsystem);
    });
  });

  /* ==========================================================================
     8. STEP & BOM RENDERING (PURE SEMANTIC HTML)
     ========================================================================== */
  function stepToggleLabel(isDone) {
    return isDone ? "\u2713 Done" : "Mark done";
  }

  function renderGeneratedSteps(steps) {
    if (!stepsList) return;
    cachedSteps = steps || [];
    stepsList.innerHTML = "";

    cachedSteps.forEach((step, idx) => {
      const stepNumber = String(step.step_order || idx + 1).padStart(2, "0");
      const stepId = step.id || stepNumber;
      const isCompleted = Boolean(step.is_completed);
      const subsystem = (step.subsystem || "mechanical").toLowerCase();
      const facility = (step.facility || "machine_shop").toLowerCase();

      const li = document.createElement("li");
      li.className = "step-card step-cleared";
      li.id = `step-card-${stepId}`;
      li.dataset.subsystem = subsystem;

      const safetyInlineHtml = step.safety_notes
        ? `<p class="step-safety-inline"><strong>&#9888; Safety Note:</strong> ${escapeHtml(step.safety_notes)}</p>`
        : "";

      const ownerName = step.assigned_to_name || "Unassigned";
      const hasTeamDropdown =
        currentProjectId &&
        Number.isInteger(Number(stepId)) &&
        Array.isArray(currentProject?.members) &&
        currentProject.members.length > 1;
      const assignControlHtml = hasTeamDropdown
        ? `<select class="step-card-assign-select" data-step-id="${escapeHtml(String(stepId))}" aria-label="Assign step owner">${buildMemberSelectOptionsHtml(step.assigned_to_user_id)}</select>`
        : "";

      const footerStatusHtml = `
        <footer class="step-status-footer">
          <button type="button" class="btn-toggle-step" data-step-id="${escapeHtml(String(stepId))}" data-completed="${isCompleted ? "true" : "false"}" aria-pressed="${isCompleted ? "true" : "false"}">
            ${stepToggleLabel(isCompleted)}
          </button>
          ${hasTeamDropdown
            ? `<span class="step-owner-field"><span class="step-assignee-label" aria-hidden="true">Owner</span>${assignControlHtml}</span>`
            : `<span class="step-assignee-pill">Owner: ${escapeHtml(ownerName)}</span>`}
          <button type="button" class="btn-jump-step" data-step-order="${escapeHtml(String(step.step_order || idx + 1))}">
            Build This Step &rarr;
          </button>
        </footer>
      `;

      li.innerHTML = `
        <article class="step-article">
          <header class="step-header">
            <span class="step-indicator"><kbd>OP ${escapeHtml(stepNumber)}</kbd></span>
            <h4 class="step-title">${escapeHtml(step.title)}</h4>
            <span class="facility-badge">[${escapeHtml(facility.toUpperCase())}]</span>
            <span class="subsystem-badge-pill"><kbd>[${escapeHtml(subsystem.toUpperCase())}]</kbd></span>
          </header>
          <p class="step-instruction">
            ${escapeHtml(step.instructions)}
          </p>
          ${safetyInlineHtml}
          ${footerStatusHtml}
        </article>
      `;

      stepsList.appendChild(li);
    });

    filterStepsBySubsystem(currentSubsystemFilter);
  }

  function renderBOMTable(bomItems) {
    if (!bomTableBody) return;
    const items = bomItems || [];
    bomTableBody.innerHTML = "";

    if (items.length === 0) {
      bomTableBody.innerHTML = `<tr class="bom-empty-row"><td colspan="4" class="table-empty-cell">${
        currentProject
          ? "This plan has no parts listed. Ask Wally to draft a bill of materials."
          : "No parts yet. Your bill of materials appears here once Wally generates a plan."
      }</td></tr>`;
      if (bomCountBadge) bomCountBadge.textContent = currentProject ? "0 ITEMS" : "NO PLAN YET";
      return;
    }

    items.forEach((item) => {
      const tr = document.createElement("tr");
      const isInStock = item.source_status === "in_stock_on_campus";
      const statusTag = isInStock
        ? `<span class="source-tag in-stock">[IN_STOCK_ON_CAMPUS]</span>`
        : `<span class="source-tag external">[EXTERNAL_PURCHASE_NEEDED]</span>`;

      let sourcingHtml = item.external_purchase_note
        ? `<em>${escapeHtml(item.external_purchase_note)}</em>`
        : `<code>${escapeHtml(item.facility ? `Campus Stockroom (${item.facility.toUpperCase()})` : "HMC Inventory")}</code>`;

      if (!isInStock) {
        // Older rows have a part number but no saved status; treat those as found.
        const dkStatus = item.digikey_status || (item.digikey_part_number ? "found" : null);
        const dkBits = [];
        if (dkStatus === "found") {
          dkBits.push(`<p class="bom-dk-status bom-dk-status--found">&#10003; Available on DigiKey</p>`);
          dkBits.push(`<small class="bom-match-note">Closest DigiKey match &mdash; check it&rsquo;s the right part before ordering.</small>`);
          const facts = [];
          if (item.digikey_part_number) facts.push(`Part #${item.digikey_part_number}`);
          if (item.unit_price_usd != null) facts.push(`$${Number(item.unit_price_usd).toFixed(2)} each`);
          if (item.stock_available != null) {
            facts.push(`${Number(item.stock_available).toLocaleString()} in stock`);
          }
          if (facts.length > 0) {
            dkBits.push(`<code>${escapeHtml(facts.join(" • "))}</code>`);
          }
          if (item.pinout_summary) {
            dkBits.push(`<small class="bom-pinout-note">Pinout/Specs: ${escapeHtml(item.pinout_summary)}</small>`);
          }
          if (item.datasheet_url && /^https?:\/\//i.test(item.datasheet_url)) {
            dkBits.push(
              `<span class="bom-dk-links"><a href="${escapeHtml(item.datasheet_url)}" target="_blank" rel="noopener noreferrer">Datasheet PDF</a></span>`
            );
          }
          if (item.product_url && /^https?:\/\//i.test(item.product_url)) {
            dkBits.push(
              `<a class="btn-view-digikey" href="${escapeHtml(item.product_url)}" target="_blank" rel="noopener noreferrer">View on DigiKey <span aria-hidden="true">&#8599;</span><span class="sr-only"> (opens in a new tab)</span></a>`
            );
          }
        } else if (dkStatus === "not_found") {
          dkBits.push(`<p class="bom-dk-status bom-dk-status--missing">&#10007; Not found on DigiKey</p>`);
          dkBits.push(
            `<small class="bom-pinout-note">Source this part from another supplier, or ask the stockroom for a substitute.</small>`
          );
        } else {
          dkBits.push(`<p class="bom-dk-status">Not checked on DigiKey yet</p>`);
          if (item.external_purchase_note) {
            dkBits.push(`<small class="bom-pinout-note">${escapeHtml(item.external_purchase_note)}</small>`);
          }
        }

        sourcingHtml = `<section class="bom-digikey-meta">${dkBits.join("")}</section>`;
      }

      tr.innerHTML = `
        <td data-label="Part"><strong>${escapeHtml(item.part_name)}</strong></td>
        <td data-label="Qty"><code>${escapeHtml(String(item.quantity_needed || 1))} pcs</code></td>
        <td data-label="Status">${statusTag}</td>
        <td data-label="Where to get it">${sourcingHtml}</td>
      `;

      bomTableBody.appendChild(tr);
    });

    if (bomCountBadge) {
      bomCountBadge.textContent = `TOTAL ITEMS: ${items.length}`;
    }
  }

  /* ==========================================================================
     10. THINKING LOADER
     ========================================================================== */
  /* --------------------------------------------------------------------------
     Large "thinking" loader shown while Gemini is working.
     Returns a handle with stop() that removes it and clears the timer.
     -------------------------------------------------------------------------- */
  // Wally poses (cropped from the character sheet) used around the build flow.
  const WALLY_POSES = {
    pensive: "/static/img/wally/pensive.webp",
    blueprint: "/static/img/wally/blueprint.webp",
  };
  const WALLY_FACE = "/static/img/wally/face.webp";

  function createThinkingLoader(label, variant = "block", pose = null) {
    const el = document.createElement("section");
    el.className = `thinking-loader thinking-loader--${variant}`;
    el.setAttribute("role", "status");
    el.setAttribute("aria-live", "polite");
    const visualHtml =
      pose && WALLY_POSES[pose]
        ? `<img class="wally-card thinking-wally" src="${WALLY_POSES[pose]}" alt="" width="196" height="196">`
        : `<span class="thinking-spinner" aria-hidden="true"></span>`;
    el.innerHTML = `
      ${visualHtml}
      <p class="thinking-text">
        <strong class="thinking-label">${escapeHtml(label)}<span class="thinking-dots" aria-hidden="true"></span></strong>
        <small class="thinking-elapsed">0s elapsed</small>
      </p>
    `;
    const elapsedEl = el.querySelector(".thinking-elapsed");
    const startedAt = Date.now();
    const timer = setInterval(() => {
      const secs = Math.floor((Date.now() - startedAt) / 1000);
      if (elapsedEl) elapsedEl.textContent = `${secs}s elapsed`;
    }, 1000);

    return {
      el,
      stop() {
        clearInterval(timer);
        el.remove();
      },
    };
  }

  /* ==========================================================================
     10B. PHASE 3: WORKSPACE STAGES (DISCOVERY, PLAN OVERVIEW & BUILD MODE)
     ========================================================================== */
  function toggleElementVisible(el, visible) {
    if (!el) return;
    if (visible) {
      el.removeAttribute("hidden");
    } else {
      el.setAttribute("hidden", "");
    }
  }

  function formatLabel(value) {
    return String(value || "")
      .replace(/_/g, " ")
      .toUpperCase();
  }

  function showDiscoveryError(errorCode, errorDetail) {
    if (!discoveryAlertBox || !discoveryAlertMessage) return;
    if (discoveryAlertTitle) {
      discoveryAlertTitle.textContent = "Couldn't build your plan";
    }
    discoveryAlertMessage.textContent = friendlyErrorText(errorCode).replace("your text is still in the box", "your answers are saved");
    const detail = document.createElement("code");
    detail.className = "alert-detail";
    detail.textContent = `${errorCode}: ${errorDetail}`;
    discoveryAlertMessage.appendChild(document.createElement("br"));
    discoveryAlertMessage.appendChild(detail);
    discoveryAlertBox.removeAttribute("hidden");
  }

  function hideDiscoveryError() {
    if (discoveryAlertBox) {
      discoveryAlertBox.setAttribute("hidden", "");
    }
  }

  /* Stage tracker: Describe -> Questions -> Plan -> Build. Plan/Build are
     clickable once a plan with steps exists; earlier stages are status only. */
  const STAGE_ORDER = ["welcome", "discovery", "plan", "build"];
  function updateStageTracker(stage, hasSteps) {
    if (!workspaceModeNav) return;
    const currentIdx = STAGE_ORDER.indexOf(stage);
    workspaceModeNav.querySelectorAll(".stage-item").forEach((item) => {
      const idx = STAGE_ORDER.indexOf(item.dataset.stage);
      const isCurrent = idx === currentIdx;
      // Plan counts as done while building; Build is never "done" until all steps are.
      const isDone = idx < currentIdx || (hasSteps && item.dataset.stage === "plan" && stage === "build");
      item.classList.toggle("is-current", isCurrent);
      item.classList.toggle("is-done", isDone && !isCurrent);
      const pill = item.querySelector(".stage-pill");
      if (pill) {
        if (isCurrent) pill.setAttribute("aria-current", "step");
        else pill.removeAttribute("aria-current");
      }
      const num = item.querySelector(".stage-num");
      if (num) num.textContent = isDone && !isCurrent ? "\u2713" : String(idx + 1);
    });
    if (btnModePlan) btnModePlan.disabled = !hasSteps;
    if (btnModeBuild) btnModeBuild.disabled = !hasSteps;
  }

  updateStageTracker("welcome", false);

  function setWorkspaceStage(stage) {
    workspaceStage = stage;
    const hasSteps = Array.isArray(cachedSteps) && cachedSteps.length > 0;

    toggleElementVisible(welcomeHero, stage === "welcome");
    updateStageTracker(stage, hasSteps);
    // Small screens: one sticky primary action above the chat bar per stage.
    toggleElementVisible(
      mobileBuildCtaRow,
      (stage === "plan" && hasSteps) || stage === "discovery" || (stage === "build" && hasSteps)
    );
    toggleElementVisible(btnMobileStartBuild, stage === "plan");
    toggleElementVisible(btnMobileGeneratePlan, stage === "discovery");
    syncMobileCompleteNext();
    toggleElementVisible(discoveryStage, stage === "discovery");
    toggleElementVisible(planOverviewSection, stage === "plan");
    toggleElementVisible(manufacturingFlowSection, stage === "plan");
    toggleElementVisible(buildModeSection, stage === "build");

    if (stage === "plan") {
      if (chatStatusBadge) chatStatusBadge.textContent = "[STATUS: READY]";
      if (chatInput) {
        chatInput.placeholder = "Ask Wally about your plan...";
      }
      if (chatActionStatus) {
        chatActionStatus.textContent = "Review your plan, then start building — or ask Wally a question.";
      }
    } else if (stage === "build") {
      renderBuildModeStep();
    } else if (stage === "discovery") {
      if (chatStatusBadge) chatStatusBadge.textContent = "[STAGE: DISCOVERY]";
      if (chatInput) {
        chatInput.placeholder = "Add details or constraints...";
      }
      if (chatActionStatus) {
        chatActionStatus.textContent = "Answer the clarifying questions above, or add notes here.";
      }
    } else {
      if (chatStatusBadge) chatStatusBadge.textContent = "[STATUS: READY]";
      if (chatInput) {
        chatInput.placeholder = "Describe a project or ask Wally...";
      }
      if (chatActionStatus) {
        chatActionStatus.textContent = "Describe what you want to build, or ask Wally a question.";
      }
    }
    renderMotivationProgress();
  }

  function renderDiscoveryQuestions(questions) {
    if (!discoveryQuestionsList) return;
    discoveryQuestionsList.innerHTML = "";

    const list = Array.isArray(questions) ? questions : [];
    if (list.length === 0) {
      const emptyItem = document.createElement("li");
      emptyItem.className = "discovery-question-item";
      emptyItem.innerHTML = `<p class="discovery-summary">Your description already covers what the plan needs. Add anything else below if you like, then click <strong>Generate Full Plan</strong>.</p>`;
      discoveryQuestionsList.appendChild(emptyItem);
      return;
    }

    list.forEach((item, idx) => {
      const li = document.createElement("li");
      li.className = "discovery-question-item";
      const inputId = `discovery-q-${idx}`;
      const category = item.category || "Vision";
      const question = item.question || "";
      const placeholder = item.placeholder || "Type your answer...";

      li.innerHTML = `
        <label for="${inputId}" class="discovery-question-label">
          <kbd>${escapeHtml(category)}</kbd>
          <span>${escapeHtml(question)}</span>
        </label>
        <textarea id="${inputId}" class="stark-textarea discovery-answer-input" rows="2" data-question="${escapeHtml(question)}" data-placeholder="${escapeHtml(placeholder)}" placeholder="${escapeHtml(placeholder)}"></textarea>
        <button type="button" class="btn-discovery-idk" aria-pressed="false" aria-controls="${inputId}">I don't know</button>
      `;
      discoveryQuestionsList.appendChild(li);
    });
  }

  function compileDiscoveryAnswers() {
    const chunks = [];
    if (discoveryQuestionsList) {
      const inputs = discoveryQuestionsList.querySelectorAll(".discovery-answer-input");
      inputs.forEach((textarea) => {
        const ans = textarea.dataset.idk === "true" ? "I don't know" : (textarea.value || "").trim();
        const q = (textarea.dataset.question || "").trim();
        if (ans) {
          chunks.push(q ? `Q: ${q}\nA: ${ans}` : ans);
        }
      });
    }

    const extra = (discoveryExtraNotes?.value || "").trim();
    if (extra) {
      chunks.push(`Additional notes: ${extra}`);
    }

    discoveryChatAnswers.forEach((note) => {
      const cleaned = (note || "").trim();
      if (cleaned) {
        chunks.push(`Note: ${cleaned}`);
      }
    });

    return chunks.length > 0 ? chunks.join("\n\n") : null;
  }

  function setDiscoveryIdk(textarea, button, isIdk) {
    textarea.dataset.idk = isIdk ? "true" : "false";
    textarea.disabled = isIdk;
    textarea.placeholder = isIdk
      ? "Marked \"I don't know\": the plan will pick a sensible default and tell you."
      : textarea.dataset.placeholder || "Type your answer...";
    button.setAttribute("aria-pressed", isIdk ? "true" : "false");
    if (isIdk) clearDiscoveryInvalid(textarea);
  }

  function clearDiscoveryInvalid(textarea) {
    textarea.removeAttribute("aria-invalid");
    textarea.closest(".discovery-question-item")?.classList.remove("is-unanswered");
    if (
      discoveryValidation &&
      discoveryQuestionsList &&
      !discoveryQuestionsList.querySelector(".discovery-question-item.is-unanswered")
    ) {
      discoveryValidation.setAttribute("hidden", "");
    }
  }

  /** Every question must be answered or explicitly marked "I don't know". */
  function validateDiscoveryAnswers() {
    if (!discoveryQuestionsList) return true;
    const missing = [];
    discoveryQuestionsList.querySelectorAll(".discovery-answer-input").forEach((textarea) => {
      const answered = textarea.dataset.idk === "true" || (textarea.value || "").trim() !== "";
      const item = textarea.closest(".discovery-question-item");
      if (answered) {
        textarea.removeAttribute("aria-invalid");
        item?.classList.remove("is-unanswered");
      } else {
        textarea.setAttribute("aria-invalid", "true");
        item?.classList.add("is-unanswered");
        missing.push(textarea);
      }
    });

    if (missing.length === 0) {
      discoveryValidation?.setAttribute("hidden", "");
      return true;
    }
    if (discoveryValidation) {
      discoveryValidation.textContent =
        missing.length === 1
          ? "1 question still needs an answer. Type one, or press \"I don't know\"."
          : `${missing.length} questions still need answers. Type one, or press "I don't know".`;
      discoveryValidation.removeAttribute("hidden");
    }
    missing[0].focus();
    return false;
  }

  discoveryQuestionsList?.addEventListener("click", (e) => {
    const button = e.target.closest(".btn-discovery-idk");
    if (!button) return;
    const textarea = document.getElementById(button.getAttribute("aria-controls"));
    if (!textarea) return;
    const nowIdk = button.getAttribute("aria-pressed") !== "true";
    setDiscoveryIdk(textarea, button, nowIdk);
    if (!nowIdk) textarea.focus();
  });

  discoveryQuestionsList?.addEventListener("input", (e) => {
    if (e.target.matches(".discovery-answer-input") && e.target.value.trim()) {
      clearDiscoveryInvalid(e.target);
    }
  });

  function renderPlanOverview(project) {
    if (!planOverviewSection || !project) return;

    if (planOverviewTitle) {
      planOverviewTitle.textContent = project.title || "Hardware Build Plan";
    }
    if (planSummaryText) {
      planSummaryText.textContent = project.plan_summary || project.description || "";
    }

    const steps = Array.isArray(cachedSteps) ? cachedSteps : [];
    const bomItems = Array.isArray(project.bom_items) ? project.bom_items : [];
    const campusCount = bomItems.filter((b) => b.source_status === "in_stock_on_campus").length;
    const externalCount = bomItems.length - campusCount;
    if (planBomSummary) {
      planBomSummary.textContent =
        bomItems.length > 0
          ? `BOM: ${bomItems.length} parts (${campusCount} on campus, ${externalCount} external orders)`
          : "BOM: No physical parts listed yet.";
    }

    const startLabel = (() => {
      if (steps.length === 0) return "Start Step-by-Step Build →";
      const clamped = Math.max(1, Math.min(currentStepOrder || 1, steps.length));
      return clamped > 1 ? `Resume Step ${clamped} of ${steps.length} →` : "Start Step-by-Step Build →";
    })();
    [btnStartBuildMode, btnMobileStartBuild].forEach((btn) => {
      if (!btn) return;
      btn.disabled = steps.length === 0;
      btn.textContent = startLabel;
    });

    renderBlockDiagram(project);
    renderExternalGuides(project.external_guides || []);
  }

  /* ==========================================================================
     10C. PHASE 4: BLOCK DIAGRAM (MERMAID) & EXTERNAL REFERENCE GUIDES
     ========================================================================== */
  async function loadMermaidLibrary() {
    if (typeof window === "undefined") return null;
    if (!mermaidLoaderPromise) {
      mermaidLoaderPromise = import(
        "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs"
      )
        .then((mod) => {
          const lib = mod?.default || mod;
          if (!lib || typeof lib.render !== "function") return null;
          lib.initialize({
            startOnLoad: false,
            securityLevel: "strict",
            theme: "base",
            themeVariables: {
              background: "#151212",
              primaryColor: "#231E1F",
              primaryTextColor: "#FFFFFF",
              primaryBorderColor: "#EE9D22",
              lineColor: "#EE9D22",
              secondaryColor: "#322B2B",
              tertiaryColor: "#1D1C16",
              fontFamily: "Inter, system-ui, sans-serif",
            },
          });
          return lib;
        })
        .catch(() => null);
    }
    return mermaidLoaderPromise;
  }

  function synthesizeClientFlowchart(project) {
    const steps = Array.isArray(project?.steps) ? project.steps : cachedSteps;
    if (!Array.isArray(steps) || steps.length === 0) return "";
    const lines = ["flowchart LR"];
    const nodeIds = [];
    steps.slice(0, 12).forEach((step, idx) => {
      const sub = String(step.subsystem || "STEP").toUpperCase();
      const rawTitle = String(step.title || `Step ${idx + 1}`)
        .replace(/"/g, "'")
        .replace(/[\[\]<>]/g, " ")
        .replace(/\s+/g, " ")
        .trim();
      const shortTitle = rawTitle.length > 48 ? `${rawTitle.slice(0, 45)}...` : rawTitle;
      const nodeId = `S${idx + 1}`;
      nodeIds.push(nodeId);
      lines.push(`  ${nodeId}["${sub}: ${shortTitle}"]`);
    });
    for (let i = 0; i < nodeIds.length - 1; i++) {
      lines.push(`  ${nodeIds[i]} --> ${nodeIds[i + 1]}`);
    }
    return lines.join("\n");
  }

  // The raw Mermaid source is only shown as a fallback when the diagram can't render.
  function setDiagramSourceExpanded(expanded) {
    if (blockDiagramSourceWrap) {
      if (expanded) blockDiagramSourceWrap.removeAttribute("hidden");
      else blockDiagramSourceWrap.setAttribute("hidden", "");
    }
  }

  async function renderBlockDiagram(project) {
    if (!projectBlockDiagram) return;
    const code = (project?.block_diagram_mermaid || "").trim() || synthesizeClientFlowchart(project);

    if (!code) {
      lastRenderedDiagramCode = "";
      if (blockDiagramCanvas) blockDiagramCanvas.innerHTML = "";
      projectBlockDiagram.setAttribute("hidden", "");
      return;
    }

    projectBlockDiagram.removeAttribute("hidden");
    if (blockDiagramSource) blockDiagramSource.textContent = code;

    if (
      code === lastRenderedDiagramCode &&
      blockDiagramCanvas &&
      blockDiagramCanvas.querySelector("svg")
    ) {
      return;
    }

    lastRenderedDiagramCode = code;
    setDiagramSourceExpanded(false);
    if (blockDiagramCanvas) {
      blockDiagramCanvas.innerHTML = `<p class="block-diagram-caption">Rendering system architecture diagram...</p>`;
    }

    const mermaid = await loadMermaidLibrary();
    if (code !== lastRenderedDiagramCode) return;

    if (!mermaid) {
      if (blockDiagramCanvas) {
        blockDiagramCanvas.innerHTML = `<p class="block-diagram-caption">Visual diagram renderer unavailable — showing Mermaid architecture source below.</p>`;
      }
      if (blockDiagramCaption) {
        blockDiagramCaption.textContent = "Mermaid source fallback (offline renderer unavailable).";
      }
      setDiagramSourceExpanded(true);
      return;
    }

    try {
      const renderId = `wally-diagram-${++diagramRenderCounter}`;
      const rendered = await mermaid.render(renderId, code);
      if (code !== lastRenderedDiagramCode) return;
      if (blockDiagramCanvas && rendered?.svg) {
        blockDiagramCanvas.innerHTML = rendered.svg;
      }
      if (blockDiagramCaption) {
        blockDiagramCaption.textContent =
          "High-level visual overview of subsystems, interfaces, and build sequence.";
      }
    } catch (err) {
      console.warn("Mermaid diagram render failed cleanly; showing source fallback:", err);
      if (blockDiagramCanvas) {
        blockDiagramCanvas.innerHTML = `<p class="block-diagram-caption">Showing Mermaid flowchart source below.</p>`;
      }
      setDiagramSourceExpanded(true);
    }
  }

  function buildGuideCardsHtml(guides) {
    return guides
      .map((g) => {
        const title = escapeHtml(g.title || "Reference Guide");
        const source = escapeHtml(g.source || "Reference");
        const url = escapeHtml(g.url);
        const why = (g.why_helpful || "").trim();
        return `
          <li class="guide-card-item">
            <article class="guide-card">
              <span class="guide-source-badge">${source}</span>
              <a class="guide-title-link" href="${url}" target="_blank" rel="noopener noreferrer">
                ${title} &#8599;
              </a>
              ${why ? `<p class="guide-why">${escapeHtml(why)}</p>` : ""}
            </article>
          </li>
        `;
      })
      .join("");
  }

  function renderExternalGuides(guides) {
    const valid = (Array.isArray(guides) ? guides : []).filter(
      (g) => g && g.title && typeof g.url === "string" && /^https?:\/\//i.test(g.url.trim())
    );
    const badgeLabel = `${valid.length} GUIDE${valid.length === 1 ? "" : "S"}`;

    if (planGuidesCountBadge) planGuidesCountBadge.textContent = badgeLabel;
    if (planGuidesList) {
      planGuidesList.innerHTML = valid.length > 0 ? buildGuideCardsHtml(valid) : "";
    }
    if (planGuidesSection) {
      if (valid.length > 0) {
        planGuidesSection.removeAttribute("hidden");
      } else {
        planGuidesSection.setAttribute("hidden", "");
      }
    }

    if (drawerGuidesCountBadge) drawerGuidesCountBadge.textContent = badgeLabel;
    if (drawerGuidesList) {
      drawerGuidesList.innerHTML =
        valid.length > 0
          ? buildGuideCardsHtml(valid)
          : `<li class="guide-empty-item">Generate or load a project plan to inspect external reference guides and similar builds.</li>`;
    }
  }

  async function persistCurrentStepOrder(newOrder) {
    if (!currentProjectId) return;
    try {
      const res = await fetch(`/api/projects/${currentProjectId}/progress`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({ current_step_order: newOrder }),
      });
      if (res.ok) {
        const updated = await res.json();
        currentProject = updated;
      }
    } catch (err) {
      console.warn("Could not persist step progress:", err);
    }
  }

  function renderBuildModeStep() {
    if (!buildModeSection) return;
    const allSteps = Array.isArray(cachedSteps) ? cachedSteps : [];
    const steps = getFilteredBuildSteps();
    const activeStudentId = Number(currentUser?.id || currentActiveStudentId || 0);

    if (buildStepScopeNav) {
      const teamSize = Array.isArray(currentProject?.members) ? currentProject.members.length : 0;
      if (allSteps.length > 0 && currentProjectId && teamSize > 1) {
        buildStepScopeNav.removeAttribute("hidden");
      } else {
        buildStepScopeNav.setAttribute("hidden", "");
      }
    }

    if (allSteps.length === 0) return;

    if (buildStepScope === "mine" && steps.length === 0) {
      activeStepCard?.setAttribute("hidden", "");
      buildMyStepsEmpty?.removeAttribute("hidden");
      if (buildStepCounter) {
        buildStepCounter.textContent = "0 ASSIGNED STEPS";
      }
      if (buildProgressBar) {
        buildProgressBar.max = 1;
        buildProgressBar.value = 0;
      }
      if (btnPrevStep) btnPrevStep.disabled = true;
      if (btnCompleteNextStep) {
        btnCompleteNextStep.disabled = true;
        btnCompleteNextStep.textContent = "No Assigned Steps";
      }
      if (chatStatusBadge) chatStatusBadge.textContent = "[STATUS: NO ASSIGNED STEPS]";
      if (chatActionStatus) {
        chatActionStatus.textContent =
          "No steps assigned to you yet. Switch to All Team Steps or assign steps in the Team panel.";
      }
      renderMotivationProgress();
      syncMobileCompleteNext();
      return;
    }

    activeStepCard?.removeAttribute("hidden");
    buildMyStepsEmpty?.setAttribute("hidden", "");
    if (btnCompleteNextStep) btnCompleteNextStep.disabled = false;

    currentStepOrder = Math.max(1, Math.min(currentStepOrder || 1, steps.length));
    const step = steps[currentStepOrder - 1];
    if (!step) return;

    const stepNum = step.step_order || currentStepOrder;
    if (buildStepCounter) {
      buildStepCounter.textContent =
        buildStepScope === "mine"
          ? `MY STEP ${currentStepOrder} OF ${steps.length} (OP ${stepNum})`
          : `STEP ${currentStepOrder} OF ${steps.length}`;
    }
    if (buildProgressBar) {
      buildProgressBar.max = steps.length;
      buildProgressBar.value = currentStepOrder;
    }

    if (activeStepNumber) {
      const padded = String(stepNum).padStart(2, "0");
      activeStepNumber.innerHTML = `<kbd>OP ${escapeHtml(padded)}</kbd>`;
    }
    if (activeStepFacility) {
      activeStepFacility.textContent = `[${formatLabel(step.facility || "general")}]`;
    }
    if (activeStepSubsystem) {
      activeStepSubsystem.innerHTML = `<kbd>[${escapeHtml(formatLabel(step.subsystem || "assembly"))}]</kbd>`;
    }

    const assigneeLabel = step.assigned_to_name
      ? Number(step.assigned_to_user_id) === activeStudentId
        ? `${step.assigned_to_name} (You)`
        : step.assigned_to_name
      : "Unassigned";
    const members = Array.isArray(currentProject?.members) ? currentProject.members : [];
    // Assignment only matters for teams (2+ members); solo builds hide the row.
    const canAssign = currentProjectId && Number.isInteger(Number(step.id)) && members.length > 1;
    if (activeStepAssignee) {
      activeStepAssignee.textContent = canAssign ? "Owner" : `Owner: ${assigneeLabel}`;
    }
    if (activeStepAssignSelect) {
      if (canAssign) {
        activeStepAssignSelect.innerHTML = buildMemberSelectOptionsHtml(step.assigned_to_user_id);
        activeStepAssignSelect.dataset.stepId = String(step.id);
        activeStepAssignSelect.removeAttribute("hidden");
      } else {
        activeStepAssignSelect.setAttribute("hidden", "");
      }
    }
    if (activeStepAssignmentRow) {
      if (currentProjectId && members.length > 1) {
        activeStepAssignmentRow.removeAttribute("hidden");
      } else {
        activeStepAssignmentRow.setAttribute("hidden", "");
      }
    }

    const isDone = Boolean(step.is_completed);
    if (activeStepStatusPill) {
      activeStepStatusPill.textContent = isDone ? "✓ COMPLETED" : "IN PROGRESS";
      activeStepStatusPill.classList.toggle("is-done", isDone);
    }
    if (activeStepTitle) {
      activeStepTitle.textContent = step.title || "";
    }
    if (activeStepInstructions) {
      activeStepInstructions.textContent = step.instructions || "";
    }

    const safetyNote = (step.safety_notes || "").trim();
    const facilityCheck = FACILITY_SAFETY_CHECKS[String(step.facility || "").toLowerCase()] || "";
    if (activeStepSafety && activeStepSafetyText) {
      let stepNote = safetyNote;
      if (!stepNote && step.requires_steward_signoff) {
        stepNote = "Verify machine guards, speed/feed setup, and required PPE with shop staff before operating equipment.";
      }
      activeStepSafetyText.textContent = stepNote;
      activeStepSafetyText.hidden = !stepNote;
      if (activeStepFacilityText) {
        activeStepFacilityText.textContent = facilityCheck;
        activeStepFacilityText.hidden = !facilityCheck;
      }
      activeStepSafety.hidden = !(stepNote || facilityCheck);
    }

    const allDone = allSteps.length > 0 && allSteps.every((s) => Boolean(s.is_completed));
    if (buildCompleteBanner) {
      if (allDone) {
        buildCompleteBanner.removeAttribute("hidden");
      } else {
        buildCompleteBanner.setAttribute("hidden", "");
      }
    }

    if (btnPrevStep) {
      btnPrevStep.disabled = currentStepOrder <= 1;
    }
    if (btnCompleteNextStep) {
      const isLast = currentStepOrder >= steps.length;
      const nextTitle = !isLast ? String(steps[currentStepOrder]?.title || "") : "";
      const shortNext = nextTitle.length > 30 ? `${nextTitle.slice(0, 29).trimEnd()}…` : nextTitle;
      btnCompleteNextStep.textContent = isLast
        ? isDone
          ? "Completed ✓"
          : "Complete Final Step ✓"
        : isDone
          ? `Next: ${shortNext || "Next Step"} →`
          : `Done · Next: ${shortNext || "Next Step"} →`;
      btnCompleteNextStep.title = nextTitle ? `Mark this step done and go to: ${nextTitle}` : "";
      // Once everything is built, the completion banner's actions take over.
      btnCompleteNextStep.hidden = isLast && isDone && allDone;
    }

    if (chatStatusBadge) {
      chatStatusBadge.textContent = `[SCOPED TO STEP ${stepNum}]`;
    }
    if (chatInput) {
      chatInput.placeholder = `Ask about Step ${stepNum}: ${step.title}`;
    }
    if (chatActionStatus) {
      chatActionStatus.textContent = `Questions you ask now are about Step ${stepNum} of ${allSteps.length}.`;
    }
    renderMotivationProgress();
    syncMobileCompleteNext();
  }

  async function startDiscoveryForIdea(idea) {
    hideChatError();
    if (btnSendChat) btnSendChat.disabled = true;
    if (chatProgress) chatProgress.removeAttribute("hidden");

    const loader = createThinkingLoader("Wally is reviewing your idea & preparing questions", "inline", "pensive");
    const loaderItem = document.createElement("li");
    loaderItem.className = "chat-message chat-model chat-thinking";
    loaderItem.appendChild(loader.el);
    if (chatThreadList) {
      chatThreadList.appendChild(loaderItem);
      loaderItem.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    if (chatStatusBadge) chatStatusBadge.textContent = "[STATUS: DISCOVERY INTERVIEW...]";

    try {
      const discoverBody = { idea };
      if (currentUser && currentUser.id) {
        discoverBody.student_id = currentUser.id;
      }
      const res = await fetch("/api/projects/discover", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify(discoverBody),
      });

      if (!res.ok) {
        const errPayload = await res.json().catch(() => ({}));
        const errCode = errPayload.error || `HTTP_${res.status}`;
        const errMsg =
          errPayload.message || errPayload.detail || res.statusText || "Could not start discovery interview.";
        showChatError(errCode, errMsg);
        return;
      }

      const data = await res.json();
      if (chatInput) chatInput.value = "";

      // New ideas come back as an unsaved draft; the project is only saved
      // once its plan is generated (POST /api/projects/generate-plan).
      const draft = data.draft || {};
      currentProject = data.project || {
        id: null,
        title: draft.title || "Hardware Prototype",
        description: draft.description || idea,
        plan_summary: draft.plan_summary || data.vision_summary || "",
        steps: [],
        bom_items: [],
        members: [],
      };
      currentProjectId = data.project ? data.project.id : null;
      currentStepOrder = 1;
      cachedSteps = [];
      discoveryChatAnswers = [];
      chatHistory = [];
      resetChatBranchesUI();

      if (topbarProjectTitle) topbarProjectTitle.textContent = currentProject.title;
      if (data.project) upsertProjectInSidebar(data.project);

      if (discoveryProjectTitle) {
        discoveryProjectTitle.textContent = currentProject.title || "Refine Your Project Vision";
      }
      if (discoveryVisionSummary) {
        discoveryVisionSummary.textContent = data.vision_summary || currentProject.plan_summary || idea;
      }
      renderDiscoveryQuestions(data.questions || []);
      if (discoveryExtraNotes) discoveryExtraNotes.value = "";
      hideDiscoveryError();

      setWorkspaceStage("discovery");
      renderTeamPanel(data.project || null);

      if (chatThreadList) {
        appendChatMessage("user", idea);
        const qCount = Array.isArray(data.questions) ? data.questions.length : 0;
        appendChatMessage(
          "model",
          qCount > 0
            ? `I've put together ${qCount} clarifying question${qCount === 1 ? "" : "s"} above for "${currentProject.title}". Answer each one (or press "I don't know"), then click "Generate Full Plan".`
            : `Your description of "${currentProject.title}" already covers what I need. Add anything else above or in chat, then click "Generate Full Plan".`
        );
      }
      discoveryStage?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (networkErr) {
      showChatError("NETWORK_TIMEOUT", networkErr.message || "Could not reach project server.");
    } finally {
      loader.stop();
      loaderItem.remove();
      if (btnSendChat) btnSendChat.disabled = false;
      if (chatProgress) chatProgress.setAttribute("hidden", "until-found");
    }
  }

  async function generateFullPlanFromDiscovery() {
    if (!currentProject) return;
    hideDiscoveryError();
    if (!validateDiscoveryAnswers()) return;

    const discoveryAnswers = compileDiscoveryAnswers();
    if (btnGenerateFullPlan) btnGenerateFullPlan.disabled = true;
    if (chatProgress) chatProgress.removeAttribute("hidden");

    const loader = createThinkingLoader("Wally is drafting your build plan & parts list", "block", "blueprint");
    if (discoveryForm) {
      discoveryForm.prepend(loader.el);
    }
    if (chatStatusBadge) chatStatusBadge.textContent = "[STATUS: GENERATING PLAN...]";

    try {
      // Drafts are saved only now, together with their plan; saved projects
      // (re-run discovery) regenerate in place.
      let res;
      if (currentProjectId) {
        res = await fetch(`/api/projects/${currentProjectId}/generate-steps`, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ discovery_answers: discoveryAnswers }),
        });
      } else if (currentUser && currentUser.id) {
        res = await fetch("/api/projects/generate-plan", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({
            title: currentProject.title,
            idea: currentProject.description,
            vision_summary: currentProject.plan_summary || null,
            discovery_answers: discoveryAnswers,
            student_id: currentUser.id,
          }),
        });
      } else {
        // Guest mode: generate plan preview without forcing sign-in or writing to DB.
        res = await fetch("/api/projects/preview-plan", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({
            title: currentProject.title,
            idea: currentProject.description,
            vision_summary: currentProject.plan_summary || null,
            discovery_answers: discoveryAnswers,
          }),
        });
      }

      if (!res.ok) {
        const errPayload = await res.json().catch(() => ({}));
        const errCode = errPayload.error || `HTTP_${res.status}`;
        const errMsg =
          errPayload.message || errPayload.detail || res.statusText || "Plan generation failed.";
        showDiscoveryError(errCode, errMsg);
        return;
      }

      const proj = await res.json();
      currentProject = proj;
      currentProjectId = proj.id || null;
      cachedSteps = proj.steps || [];
      currentStepOrder = proj.current_step_order || 1;

      if (proj.id) {
        upsertProjectInSidebar(proj);
      }
      renderGeneratedSteps(cachedSteps);
      renderBOMTable(proj.bom_items || []);
      renderPlanOverview(proj);
      renderTeamPanel(proj);
      setWorkspaceStage("plan");
      renderAccountPanel();
      if (proj.id) {
        await loadProjectThreads(proj.id);
      } else {
        resetChatBranchesUI();
        if (authEnabled && typeof showToast === "function") {
          showToast("Plan ready (Guest Mode) — sign in in the bottom-left to save it.", { durationMs: 7000 });
        }
      }

      appendChatMessage(
        "model",
        `Generated your ${cachedSteps.length}-step build plan for "${proj.title}". Review the overview above or click "Start Step-by-Step Build" to work one step at a time.`
      );
      planOverviewSection?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (networkErr) {
      showDiscoveryError("NETWORK_TIMEOUT", networkErr.message || "Could not connect to server.");
    } finally {
      loader.stop();
      if (btnGenerateFullPlan) btnGenerateFullPlan.disabled = false;
      if (chatProgress) chatProgress.setAttribute("hidden", "until-found");
    }
  }

  discoveryForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    generateFullPlanFromDiscovery();
  });
  btnRetryPlanGen?.addEventListener("click", () => generateFullPlanFromDiscovery());

  btnModePlan?.addEventListener("click", () => setWorkspaceStage("plan"));
  btnModeBuild?.addEventListener("click", () => setWorkspaceStage("build"));
  btnStartBuildMode?.addEventListener("click", () => setWorkspaceStage("build"));
  btnMobileStartBuild?.addEventListener("click", () => setWorkspaceStage("build"));
  btnMobileCompleteNext?.addEventListener("click", () => {
    if (btnCompleteNextStep && !btnCompleteNextStep.disabled) btnCompleteNextStep.click();
  });
  btnMobileGeneratePlan?.addEventListener("click", () => {
    // Same path as the in-form button (validation, loader, honest errors).
    if (btnGenerateFullPlan && !btnGenerateFullPlan.disabled) btnGenerateFullPlan.click();
  });
  btnBackToPlan?.addEventListener("click", () => setWorkspaceStage("plan"));
  btnOpenBomDrawer?.addEventListener("click", () => switchTab("tab-copilot"));

  btnPrevStep?.addEventListener("click", async () => {
    const steps = getFilteredBuildSteps();
    if (currentStepOrder <= 1 || steps.length === 0) return;
    currentStepOrder -= 1;
    renderBuildModeStep();
    const targetStep = steps[currentStepOrder - 1];
    await persistCurrentStepOrder(targetStep?.step_order || currentStepOrder);
  });

  btnAskAboutStep?.addEventListener("click", () => {
    if (!chatInput) return;
    chatInput.focus();
    chatInput.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });

  /* --------------------------------------------------------------------------
     Toast: short confirmation with an optional action (e.g. Undo).
     -------------------------------------------------------------------------- */
  const appToast = document.getElementById("app-toast");
  const appToastText = document.getElementById("app-toast-text");
  const btnToastAction = document.getElementById("btn-toast-action");
  let toastTimer = null;
  let toastActionHandler = null;

  function hideToast() {
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = null;
    toastActionHandler = null;
    appToast?.setAttribute("hidden", "");
  }

  function showToast(message, { actionLabel = "", onAction = null, isError = false, durationMs = 6000 } = {}) {
    if (!appToast || !appToastText) return;
    if (toastTimer) clearTimeout(toastTimer);
    appToastText.textContent = message;
    appToast.classList.toggle("is-error", isError);
    toastActionHandler = onAction;
    if (btnToastAction) {
      btnToastAction.textContent = actionLabel;
      btnToastAction.hidden = !(actionLabel && onAction);
    }
    appToast.removeAttribute("hidden");
    toastTimer = setTimeout(hideToast, durationMs);
  }

  btnToastAction?.addEventListener("click", async () => {
    const handler = toastActionHandler;
    hideToast();
    if (handler) await handler();
  });

  /* Persist a step's completion (server for saved projects, locally for
     samples) and sync every view of it. Returns false on failure. */
  async function setStepCompleted(step, isCompleted) {
    if (currentProjectId && Number.isInteger(Number(step.id))) {
      const studentId = await ensureStudentUser();
      if (!studentId) return false;
      try {
        const response = await fetch(`/api/steps/${step.id}/toggle-complete`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ student_id: studentId, is_completed: isCompleted }),
        });
        if (!response.ok) {
          const errPayload = await response.json().catch(() => ({}));
          showToast(`Couldn't update the step: ${errPayload.detail || response.statusText}. Try again.`, { isError: true });
          return false;
        }
        const updated = await response.json();
        step.is_completed = Boolean(updated.is_completed);
      } catch (err) {
        showToast("Couldn't reach the server to update the step. Check your connection and try again.", { isError: true });
        return false;
      }
    } else {
      step.is_completed = isCompleted;
    }

    const listBtn = stepsList?.querySelector(`.btn-toggle-step[data-step-id="${step.id}"]`);
    if (listBtn) {
      listBtn.dataset.completed = step.is_completed ? "true" : "false";
      listBtn.textContent = stepToggleLabel(step.is_completed);
      listBtn.setAttribute("aria-pressed", step.is_completed ? "true" : "false");
    }
    renderPlanOverview(currentProject);
    renderMotivationProgress();
    return true;
  }

  btnCompleteNextStep?.addEventListener("click", async () => {
    const steps = getFilteredBuildSteps();
    const fromOrder = currentStepOrder;
    const step = steps[fromOrder - 1];
    if (!step) return;

    const wasCompleted = Boolean(step.is_completed);
    if (!wasCompleted) {
      const ok = await setStepCompleted(step, true);
      if (!ok) return;
    }

    if (currentStepOrder < steps.length) {
      currentStepOrder += 1;
      renderBuildModeStep();
      const nextStep = steps[currentStepOrder - 1];
      await persistCurrentStepOrder(nextStep?.step_order || currentStepOrder);
    } else {
      renderBuildModeStep();
    }

    if (!wasCompleted) {
      const opLabel = `OP ${String(step.step_order || fromOrder).padStart(2, "0")}`;
      showToast(`${opLabel} marked done.`, {
        actionLabel: "Undo",
        onAction: async () => {
          const ok = await setStepCompleted(step, false);
          if (!ok) return;
          currentStepOrder = fromOrder;
          renderBuildModeStep();
          await persistCurrentStepOrder(step.step_order || fromOrder);
          showToast(`${opLabel} reopened.`, { durationMs: 3000 });
        },
      });
    }
  });

  /* End-of-build actions */
  document.getElementById("btn-final-checks")?.addEventListener("click", () => {
    if (!chatInput) return;
    chatInput.value =
      "Every step is done. What final assembly, fit, and functional tests should I run before calling this finished?";
    chatInput.dispatchEvent(new Event("input", { bubbles: true }));
    chatInput.focus();
    if (chatActionStatus) chatActionStatus.textContent = "Edit if you like, then press Enter to ask Wally.";
  });

  document.getElementById("btn-complete-back-to-plan")?.addEventListener("click", () => setWorkspaceStage("plan"));

  document.getElementById("btn-export-build-log")?.addEventListener("click", () => {
    const steps = Array.isArray(cachedSteps) ? cachedSteps : [];
    const title = currentProject?.title || "Hardware Project";
    const lines = [
      `${title} — Build Log`,
      `Exported ${new Date().toLocaleString()}`,
      "",
      ...steps.map((s, i) => {
        const num = String(s.step_order || i + 1).padStart(2, "0");
        const status = s.is_completed ? "[x]" : "[ ]";
        const owner = s.assigned_to_name ? ` (owner: ${s.assigned_to_name})` : "";
        const where = s.facility ? ` @ ${formatLabel(s.facility)}` : "";
        return `${status} OP ${num} — ${s.title || ""}${where}${owner}\n    ${s.instructions || ""}`;
      }),
    ];
    const bom = Array.isArray(currentProject?.bom_items) ? currentProject.bom_items : [];
    if (bom.length > 0) {
      lines.push("", "Bill of Materials:");
      bom.forEach((b) => lines.push(`- ${b.part_name} × ${b.quantity_needed || 1}`));
    }
    const blob = new Blob([lines.join("\n")], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${title.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase() || "build"}-log.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast("Build log downloaded.", { durationMs: 3000 });
  });

  /* ==========================================================================
     10D. PHASE 5: FORKABLE MULTI-PATH CHAT BRANCHES
     ========================================================================== */
  function formatSubsystemEmoji(sub) {
    const key = String(sub || "").toLowerCase();
    if (key === "electrical") return "⚡";
    if (key === "mechanical") return "⚙";
    if (key === "firmware") return "💻";
    if (key === "assembly") return "🔧";
    if (key === "aesthetic") return "🎨";
    return "🌿";
  }

  function resetChatBranchesUI() {
    projectThreads = [];
    activeThreadId = null;
    activeThread = null;
    pendingForkMessageId = null;
    if (chatBranchList) chatBranchList.innerHTML = "";
    chatBranchNav?.setAttribute("hidden", "");
    chatBranchContext?.setAttribute("hidden", "");
  }

  function renderBranchBar() {
    if (!chatBranchNav || !chatBranchList) return;
    if (!currentProjectId || !Array.isArray(projectThreads) || projectThreads.length === 0) {
      chatBranchNav.setAttribute("hidden", "");
      chatBranchContext?.setAttribute("hidden", "");
      return;
    }

    chatBranchNav.removeAttribute("hidden");
    chatBranchList.innerHTML = "";

    projectThreads.forEach((t) => {
      const li = document.createElement("li");
      li.className = "branch-pill-item";
      const isActive = t.id === activeThreadId;
      const icon = t.parent_thread_id ? formatSubsystemEmoji(t.subsystem_focus) : "💬";
      li.innerHTML = `
        <button type="button" class="branch-pill-btn ${isActive ? "active" : ""}" data-thread-id="${escapeHtml(String(t.id))}" ${isActive ? 'aria-current="true"' : ""}>
          <span>${escapeHtml(icon)}</span>
          <span>${escapeHtml(t.label)}</span>
          <kbd class="branch-pill-count">${escapeHtml(String(t.message_count ?? 0))}</kbd>
        </button>
      `;
      chatBranchList.appendChild(li);
    });

    if (chatBranchContext) {
      if (activeThread && activeThread.parent_thread_id) {
        const focusLabel = activeThread.subsystem_focus
          ? ` • Focus: ${String(activeThread.subsystem_focus).toUpperCase()}`
          : "";
        chatBranchContext.textContent = `Branch: ${activeThread.label}${focusLabel}`;
        chatBranchContext.removeAttribute("hidden");
      } else {
        chatBranchContext.textContent = "";
        chatBranchContext.setAttribute("hidden", "");
      }
    }
  }

  async function selectThread(threadId) {
    if (!threadId) return;
    try {
      const res = await fetch(`/api/threads/${threadId}/messages`, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!res.ok) return;

      const detail = await res.json();
      activeThread = detail.thread;
      activeThreadId = detail.thread.id;

      const idx = projectThreads.findIndex((t) => t.id === activeThread.id);
      if (idx >= 0) {
        projectThreads[idx] = activeThread;
      }
      renderBranchBar();

      const msgs = Array.isArray(detail.messages) ? detail.messages : [];
      chatHistory = msgs.map((m) => ({ role: m.role, content: m.content }));

      if (chatThreadList) {
        chatThreadList.innerHTML = "";
        if (msgs.length === 0) {
          const branchMsg = activeThread.parent_thread_id
            ? `Branch "${activeThread.label}" is ready.${activeThread.subsystem_focus ? ` Focused on ${String(activeThread.subsystem_focus).toUpperCase()}.` : ""} Ask your follow-up question below.`
            : `Loaded workspace thread for "${currentProject?.title || "your project"}". Ask a question below, or branch the chat to explore one subsystem separately.`;
          appendChatMessage("model", branchMsg, { skipScroll: true });
        } else {
          let insertedDivider = false;
          const hasInherited = msgs.some((m) => Boolean(m.is_inherited));
          msgs.forEach((m) => {
            if (hasInherited && !m.is_inherited && !insertedDivider) {
              insertedDivider = true;
              const divLi = document.createElement("li");
              divLi.className = "chat-fork-divider";
              divLi.setAttribute("role", "separator");
              divLi.innerHTML = `<span>Forked into ${escapeHtml(activeThread.label)}</span>`;
              chatThreadList.appendChild(divLi);
            }
            appendChatMessage(m.role, m.content, {
              messageId: m.id,
              isInherited: Boolean(m.is_inherited),
              skipScroll: true,
            });
          });
          if (hasInherited && !insertedDivider) {
            const divLi = document.createElement("li");
            divLi.className = "chat-fork-divider";
            divLi.setAttribute("role", "separator");
            divLi.innerHTML = `<span>Forked into ${escapeHtml(activeThread.label)} — ask below</span>`;
            chatThreadList.appendChild(divLi);
          }
        }
      }
    } catch (err) {
      console.warn("Could not load thread messages:", err);
    }
  }

  async function loadProjectThreads(projectId, preferredThreadId = null) {
    if (!projectId) {
      resetChatBranchesUI();
      return;
    }
    try {
      const res = await fetch(`/api/projects/${projectId}/threads`, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!res.ok) return;
      const list = await res.json();
      projectThreads = Array.isArray(list) ? list : [];
      if (projectThreads.length === 0) {
        resetChatBranchesUI();
        return;
      }
      const target =
        preferredThreadId && projectThreads.some((t) => t.id === preferredThreadId)
          ? preferredThreadId
          : projectThreads[0].id;
      await selectThread(target);
    } catch (err) {
      console.warn("Could not load project chat threads:", err);
    }
  }

  function openForkModal(messageId = null) {
    if (!activeThreadId) return;
    pendingForkMessageId = messageId;
    if (forkModalHint) {
      forkModalHint.textContent = messageId
        ? "Branch from the selected message to ask questions along a focused path."
        : "Branch from the current point in this conversation.";
    }
    if (forkErrorMsg) {
      forkErrorMsg.textContent = "";
      forkErrorMsg.setAttribute("hidden", "");
    }
    if (forkLabelInput) forkLabelInput.value = "";
    if (forkSubsystemSelect) {
      const steps = getFilteredBuildSteps();
      const activeStep =
        workspaceStage === "build" && Array.isArray(steps)
          ? steps[currentStepOrder - 1]
          : null;
      forkSubsystemSelect.value = activeStep?.subsystem ? String(activeStep.subsystem).toLowerCase() : "";
    }

    if (forkChatModal && typeof forkChatModal.showModal === "function") {
      if (!forkChatModal.open) forkChatModal.showModal();
    } else {
      forkChatModal?.setAttribute("open", "");
    }
  }

  function closeForkModal() {
    if (forkChatModal && typeof forkChatModal.close === "function" && forkChatModal.open) {
      forkChatModal.close();
    } else {
      forkChatModal?.removeAttribute("open");
    }
    forkChatForm?.reset();
    pendingForkMessageId = null;
    if (forkErrorMsg) {
      forkErrorMsg.textContent = "";
      forkErrorMsg.setAttribute("hidden", "");
    }
  }

  function attachForkButtonToMessageEl(li, messageId) {
    if (!li || messageId == null) return;
    const meta = li.querySelector(".chat-meta");
    if (!meta || meta.querySelector(".btn-fork-message")) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-fork-message";
    btn.dataset.messageId = String(messageId);
    btn.title = "Fork conversation from this message";
    btn.textContent = "⌥ Branch from here";
    meta.appendChild(btn);
  }

  chatBranchList?.addEventListener("click", (e) => {
    const btn = e.target.closest(".branch-pill-btn");
    if (!btn) return;
    const tid = Number(btn.dataset.threadId);
    if (tid && tid !== activeThreadId) {
      selectThread(tid);
    }
  });

  btnNewForkFromTip?.addEventListener("click", () => {
    openForkModal(null);
  });

  chatThreadList?.addEventListener("click", (e) => {
    const forkBtn = e.target.closest(".btn-fork-message");
    if (!forkBtn) return;
    const mid = Number(forkBtn.dataset.messageId);
    openForkModal(Number.isInteger(mid) ? mid : null);
  });

  btnForkCancel?.addEventListener("click", () => closeForkModal());

  forkChatForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!activeThreadId) return;

    if (forkErrorMsg) {
      forkErrorMsg.textContent = "";
      forkErrorMsg.setAttribute("hidden", "");
    }

    const label = (forkLabelInput?.value || "").trim() || null;
    const subsystem = (forkSubsystemSelect?.value || "").trim() || null;
    const steps = getFilteredBuildSteps();
    const activeStep =
      workspaceStage === "build" && Array.isArray(steps)
        ? steps[currentStepOrder - 1]
        : null;
    const stepId =
      activeStep && Number.isInteger(Number(activeStep.id)) ? Number(activeStep.id) : null;

    if (btnForkSubmit) btnForkSubmit.disabled = true;
    try {
      const res = await fetch(`/api/threads/${activeThreadId}/fork`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({
          fork_from_message_id: pendingForkMessageId,
          label,
          subsystem_focus: subsystem,
          step_id: stepId,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (forkErrorMsg) {
          forkErrorMsg.textContent = data?.detail || "Could not create chat branch.";
          forkErrorMsg.removeAttribute("hidden");
        }
        return;
      }
      closeForkModal();
      if (data?.thread) {
        projectThreads.push(data.thread);
        await selectThread(data.thread.id);
      }
    } catch (err) {
      if (forkErrorMsg) {
        forkErrorMsg.textContent = "Network error while forking branch.";
        forkErrorMsg.removeAttribute("hidden");
      }
    } finally {
      if (btnForkSubmit) btnForkSubmit.disabled = false;
    }
  });

  /* ==========================================================================
     10E. PHASE 6: MOTIVATION PROGRESS BAR & GROUP TEAM COLLABORATION
     ========================================================================== */
  function getMotivationMessage(pct, completedCount, totalCount) {
    if (!totalCount) return "Generate or load a project plan to track build milestones.";
    if (pct >= 100) return "Build Complete! Ready for showcase & steward signoff.";
    if (pct >= 75) return "Final push — integration & verification ahead!";
    if (pct >= 50) return "Halfway there — momentum is building!";
    if (pct >= 25) return "Strong start — subsystems are taking shape!";
    if (completedCount > 0) return "First milestone locked in — keep moving!";
    return "Kick off OP 01 to build team momentum.";
  }

  function renderMotivationProgress() {
    if (!projectProgressStrip) return;
    const steps =
      Array.isArray(cachedSteps) && cachedSteps.length > 0
        ? cachedSteps
        : Array.isArray(currentProject?.steps)
        ? currentProject.steps
        : [];

    if (steps.length === 0) {
      projectProgressStrip.setAttribute("hidden", "");
      if (projectMotivationProgress) {
        projectMotivationProgress.max = 100;
        projectMotivationProgress.value = 0;
      }
      if (progressSubsystemMinis) progressSubsystemMinis.innerHTML = "";
      return;
    }

    projectProgressStrip.removeAttribute("hidden");
    const total = steps.length;
    const done = steps.filter((s) => Boolean(s.is_completed)).length;
    const pct = Math.round((done / total) * 100);

    if (progressStripLabel) {
      progressStripLabel.textContent = `${pct}% COMPLETE (${done}/${total} STEPS)`;
    }
    if (progressStripCheer) {
      progressStripCheer.textContent = getMotivationMessage(pct, done, total);
    }
    if (projectMotivationProgress) {
      projectMotivationProgress.max = 100;
      projectMotivationProgress.value = pct;
    }

    if (progressSubsystemMinis) {
      const grouped = new Map();
      steps.forEach((step) => {
        const key = String(step.subsystem || "assembly").toLowerCase();
        const entry = grouped.get(key) || { done: 0, total: 0 };
        entry.total += 1;
        if (step.is_completed) entry.done += 1;
        grouped.set(key, entry);
      });

      const pillsHtml = [];
      grouped.forEach((counts, key) => {
        const completeClass = counts.done === counts.total ? " is-complete" : "";
        pillsHtml.push(
          `<li class="subsystem-mini-pill${completeClass}">${formatSubsystemEmoji(key)} <strong>${escapeHtml(
            formatLabel(key)
          )}</strong> <code>${counts.done}/${counts.total}</code></li>`
        );
      });
      progressSubsystemMinis.innerHTML = pillsHtml.join("");
    }
  }

  function getFilteredBuildSteps() {
    const steps = Array.isArray(cachedSteps) ? cachedSteps : [];
    if (buildStepScope !== "mine") return steps;
    const myId = Number(currentUser?.id || currentActiveStudentId || 0);
    if (!myId) return steps;
    return steps.filter((s) => Number(s.assigned_to_user_id) === myId);
  }

  function setBuildStepScope(scope, options = {}) {
    const { render = true } = options;
    buildStepScope = scope === "mine" ? "mine" : "all";
    btnScopeAllSteps?.classList.toggle("active", buildStepScope === "all");
    btnScopeAllSteps?.setAttribute("aria-pressed", buildStepScope === "all" ? "true" : "false");
    btnScopeMySteps?.classList.toggle("active", buildStepScope === "mine");
    btnScopeMySteps?.setAttribute("aria-pressed", buildStepScope === "mine" ? "true" : "false");

    if (render) {
      currentStepOrder = 1;
      if (workspaceStage === "build") {
        renderBuildModeStep();
      }
    }
  }

  function showTeamStatus(message, isError = false) {
    if (!teamActionStatus) return;
    if (!message) {
      teamActionStatus.textContent = "";
      teamActionStatus.classList.remove("is-error");
      teamActionStatus.setAttribute("hidden", "");
      return;
    }
    teamActionStatus.textContent = message;
    teamActionStatus.classList.toggle("is-error", Boolean(isError));
    teamActionStatus.removeAttribute("hidden");
  }

  function buildMemberSelectOptionsHtml(selectedUserId) {
    const members = Array.isArray(currentProject?.members) ? currentProject.members : [];
    const options = [`<option value="">Unassigned</option>`];
    members.forEach((m) => {
      const uid = Number(m.user_id);
      const selected =
        selectedUserId != null && Number(selectedUserId) === uid ? " selected" : "";
      const subTag = m.assigned_subsystem ? ` (${escapeHtml(formatLabel(m.assigned_subsystem))})` : "";
      const name = m.name || m.email || `User #${uid}`;
      options.push(
        `<option value="${escapeHtml(String(uid))}"${selected}>${escapeHtml(name)}${subTag}</option>`
      );
    });
    return options.join("");
  }

  function renderTeamPanel(project) {
    const members = Array.isArray(project?.members) ? project.members : [];
    const activeStudentId = Number(currentUser?.id || currentActiveStudentId || 0);
    const hasProject = Boolean(project && project.id);

    if (teamCountBadge) {
      teamCountBadge.textContent = `${members.length} MEMBER${members.length === 1 ? "" : "S"}`;
    }

    if (teamInviteBar && teamInviteCode) {
      if (hasProject && project.invite_code) {
        teamInviteCode.textContent = project.invite_code;
        teamInviteBar.removeAttribute("hidden");
      } else {
        teamInviteCode.textContent = "------";
        teamInviteBar.setAttribute("hidden", "");
      }
    }

    if (teamInviteEmail) teamInviteEmail.disabled = !hasProject;
    if (teamInviteSubsystem) teamInviteSubsystem.disabled = !hasProject;
    if (btnInviteMember) btnInviteMember.disabled = !hasProject;
    // The owner/teammates of a saved project can invite by email.
    if (teamInviteForm) teamInviteForm.hidden = !hasProject;

    if (!teamMembersList) return;
    if (!hasProject || members.length === 0) {
      const emptyMsg = workspaceStage === "discovery" && !hasProject
        ? "Generate your plan first; then you can invite teammates and assign subsystem leads."
        : currentProject && !hasProject
        ? "Sample plans can't be shared. Describe your own project to invite teammates, or paste a join code below."
        : "Describe your own project to invite teammates and assign subsystem leads, or paste a join code below.";
      teamMembersList.innerHTML = `<li class="team-empty-item">${emptyMsg}</li>`;
      if (teamCountBadge && !hasProject) teamCountBadge.textContent = "SOLO BUILD";
      return;
    }

    const subsystemOptions = [
      { value: "", label: "General / Shared" },
      { value: "electrical", label: "Electrical Lead" },
      { value: "mechanical", label: "Mechanical Lead" },
      { value: "firmware", label: "Firmware Lead" },
      { value: "assembly", label: "Assembly Lead" },
      { value: "aesthetic", label: "Aesthetic / Enclosures" },
    ];

    teamMembersList.innerHTML = members
      .map((m) => {
        const uid = Number(m.user_id);
        const isOwner = m.role === "owner";
        const isSelf = activeStudentId > 0 && uid === activeStudentId;
        const focusVal = String(m.assigned_subsystem || "").toLowerCase();
        const optsHtml = subsystemOptions
          .map(
            (opt) =>
              `<option value="${opt.value}"${opt.value === focusVal ? " selected" : ""}>${opt.label}</option>`
          )
          .join("");
        const removeBtn = !isOwner
          ? `<button type="button" class="btn-remove-member" data-user-id="${escapeHtml(String(uid))}" aria-label="Remove ${escapeHtml(m.name || "teammate")} from team">Remove</button>`
          : "";

        return `
          <li class="team-member-item" data-user-id="${escapeHtml(String(uid))}">
            <article class="team-member-card">
              <span class="team-member-meta">
                <strong>${escapeHtml(m.name || m.email || "Teammate")}</strong>
                ${isOwner ? '<kbd class="team-role-badge">OWNER</kbd>' : ""}
                ${isSelf ? '<kbd class="team-you-badge">YOU</kbd>' : ""}
                <small>${escapeHtml(m.email || "")}</small>
              </span>
              <span class="team-member-controls">
                <select class="team-member-subsystem-select team-subsystem-select" data-user-id="${escapeHtml(String(uid))}" aria-label="Role for ${escapeHtml(m.name || "teammate")}">
                  ${optsHtml}
                </select>
                ${removeBtn}
              </span>
            </article>
          </li>
        `;
      })
      .join("");
  }

  function applyUpdatedProjectData(proj) {
    if (!proj) return;
    currentProject = proj;
    currentProjectId = proj.id;
    cachedSteps = Array.isArray(proj.steps) ? proj.steps : [];

    upsertProjectInSidebar(proj);
    renderGeneratedSteps(cachedSteps);
    renderBOMTable(proj.bom_items || []);
    renderPlanOverview(proj);
    renderTeamPanel(proj);
    renderMotivationProgress();
    if (workspaceStage === "build") {
      renderBuildModeStep();
    }
  }

  async function assignStepOwner(stepId, assignedToUserId) {
    if (!currentProjectId || !Number.isInteger(Number(stepId))) return;
    const studentId = await ensureStudentUser();
    if (!studentId) return;

    try {
      const res = await fetch(`/api/steps/${stepId}/assign`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({ assigned_to_user_id: assignedToUserId }),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        showTeamStatus(payload.detail || "Could not assign step owner.", true);
        renderGeneratedSteps(cachedSteps);
        if (workspaceStage === "build") renderBuildModeStep();
        return;
      }

      const matching = (cachedSteps || []).find((s) => Number(s.id) === Number(stepId));
      if (matching) {
        matching.assigned_to_user_id = payload.assigned_to_user_id ?? null;
        matching.assigned_to_name = payload.assigned_to_name ?? null;
      }
      renderGeneratedSteps(cachedSteps);
      if (workspaceStage === "build") renderBuildModeStep();
      showTeamStatus(
        payload.assigned_to_name
          ? `Assigned step OP ${String(payload.step_order || "").padStart(2, "0")} to ${payload.assigned_to_name}.`
          : `Cleared owner assignment for OP ${String(payload.step_order || "").padStart(2, "0")}.`
      );
    } catch (err) {
      showTeamStatus(err.message || "Network error assigning step.", true);
    }
  }

  btnOpenTeamDrawer?.addEventListener("click", () => {
    switchTab("tab-copilot");
    drawerTeamSection?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });

  btnCopyInviteCode?.addEventListener("click", async () => {
    const code = (teamInviteCode?.textContent || "").trim();
    if (!code || code === "------") return;
    try {
      await navigator.clipboard?.writeText(code);
      showTeamStatus(`Copied invite code ${code} to clipboard.`);
    } catch (_) {
      showTeamStatus(`Share invite code: ${code}`);
    }
  });

  teamInviteForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!currentProjectId) {
      showTeamStatus("Select or generate a saved project before inviting teammates.", true);
      return;
    }
    const studentId = await ensureStudentUser();
    if (!studentId) return;

    const email = (teamInviteEmail?.value || "").trim();
    const subsystem = (teamInviteSubsystem?.value || "").trim() || null;
    if (!email) return;

    if (btnInviteMember) btnInviteMember.disabled = true;
    showTeamStatus("");
    try {
      const res = await fetch(`/api/projects/${currentProjectId}/members`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({ email, assigned_subsystem: subsystem || null }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showTeamStatus(data.detail || "Could not add teammate.", true);
        return;
      }
      if (teamInviteEmail) teamInviteEmail.value = "";
      if (teamInviteSubsystem) teamInviteSubsystem.value = "";
      if (Array.isArray(data?.members)) {
        applyUpdatedProjectData(data);
      } else {
        await loadDatabaseProject(currentProjectId);
      }
      showTeamStatus(`Added ${email} to project team.`);
    } catch (err) {
      showTeamStatus(err.message || "Network error adding teammate.", true);
    } finally {
      if (btnInviteMember) btnInviteMember.disabled = false;
    }
  });

  teamJoinForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const studentId = await ensureStudentUser();
    if (!studentId) return;

    const inviteCode = (teamJoinCodeInput?.value || "").trim().toUpperCase();
    const subsystem = (teamJoinSubsystem?.value || "").trim() || null;
    if (!inviteCode) return;

    if (btnJoinProjectCode) btnJoinProjectCode.disabled = true;
    showTeamStatus("");
    try {
      const res = await fetch("/api/projects/join", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({ invite_code: inviteCode, assigned_subsystem: subsystem || null }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showTeamStatus(data.detail || "Invalid or expired join code.", true);
        return;
      }
      if (teamJoinCodeInput) teamJoinCodeInput.value = "";
      if (teamJoinSubsystem) teamJoinSubsystem.value = "";

      if (data?.id && Array.isArray(data?.steps)) {
        applyUpdatedProjectData(data);
        setWorkspaceStage(cachedSteps.length > 0 ? "plan" : "welcome");
        await loadProjectThreads(data.id);
      } else if (data?.id) {
        await loadDatabaseProject(data.id);
      }
      showTeamStatus(`Joined project "${data.title || inviteCode}"!`);
    } catch (err) {
      showTeamStatus(err.message || "Network error joining project.", true);
    } finally {
      if (btnJoinProjectCode) btnJoinProjectCode.disabled = false;
    }
  });

  teamMembersList?.addEventListener("change", async (e) => {
    const subSelect = e.target.closest(".team-member-subsystem-select");
    if (!subSelect || !currentProjectId) return;
    const memberUserId = subSelect.dataset.userId;
    const subsystem = (subSelect.value || "").trim() || null;

    try {
      const res = await fetch(`/api/projects/${currentProjectId}/members/${memberUserId}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({ assigned_subsystem: subsystem, auto_assign_steps: true }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showTeamStatus(data.detail || "Could not update teammate role.", true);
        renderTeamPanel(currentProject);
        return;
      }
      if (Array.isArray(data?.members)) {
        applyUpdatedProjectData(data);
      } else {
        await loadDatabaseProject(currentProjectId);
      }
      showTeamStatus(
        subsystem
          ? `Updated lead role to ${formatLabel(subsystem)} and synced matching steps.`
          : "Updated teammate role to General / Shared."
      );
    } catch (err) {
      showTeamStatus(err.message || "Network error updating teammate.", true);
    }
  });

  teamMembersList?.addEventListener("click", async (e) => {
    const removeBtn = e.target.closest(".btn-remove-member");
    if (!removeBtn || !currentProjectId) return;
    const memberUserId = removeBtn.dataset.userId;
    const memberName =
      removeBtn.closest(".team-member-item")?.querySelector(".team-member-meta strong")?.textContent || "this teammate";
    if (!window.confirm(`Remove ${memberName} from the team? Their assigned steps will become unassigned.`)) return;

    try {
      const res = await fetch(`/api/projects/${currentProjectId}/members/${memberUserId}`, {
        method: "DELETE",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showTeamStatus(data.detail || "Could not remove teammate.", true);
        return;
      }
      if (Array.isArray(data?.members)) {
        applyUpdatedProjectData(data);
      } else {
        await loadDatabaseProject(currentProjectId);
      }
      showTeamStatus("Teammate removed from project.");
    } catch (err) {
      showTeamStatus(err.message || "Network error removing teammate.", true);
    }
  });

  btnScopeAllSteps?.addEventListener("click", () => setBuildStepScope("all"));
  btnScopeMySteps?.addEventListener("click", () => setBuildStepScope("mine"));
  btnResetStepScope?.addEventListener("click", () => setBuildStepScope("all"));

  activeStepAssignSelect?.addEventListener("change", async () => {
    const stepId = activeStepAssignSelect.dataset.stepId;
    const rawVal = activeStepAssignSelect.value;
    const assignedToUserId = rawVal ? parseInt(rawVal, 10) : null;
    await assignStepOwner(stepId, assignedToUserId);
  });

  /* ==========================================================================
     10F. PHASE 7: LIVE HMC SHOPS SCRAPER & DIGIKEY BOM LOOKUP
     ========================================================================== */
  function showDigikeyStatus(msg, isError = false) {
    if (!digikeyActionStatus) return;
    if (!msg) {
      digikeyActionStatus.textContent = "";
      digikeyActionStatus.classList.remove("is-error");
      digikeyActionStatus.setAttribute("hidden", "");
      return;
    }
    digikeyActionStatus.textContent = msg;
    digikeyActionStatus.classList.toggle("is-error", Boolean(isError));
    digikeyActionStatus.removeAttribute("hidden");
  }

  async function enrichBOMWithDigikey(bomItemId = null) {
    if (!currentProjectId) {
      showDigikeyStatus(
        currentUser
          ? "Generate or open a saved project before looking up DigiKey parts."
          : "Sign in in the bottom-left to save your build and look up DigiKey parts.",
        true
      );
      return;
    }
    if (btnEnrichAllDigikey) btnEnrichAllDigikey.disabled = true;
    showDigikeyStatus("Querying DigiKey API for pricing, datasheets & pinouts...");

    try {
      const res = await fetch(`/api/projects/${currentProjectId}/bom/enrich-digikey`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify(bomItemId != null ? { bom_item_id: Number(bomItemId) } : {}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = data.message || data.detail || `DigiKey lookup failed (HTTP ${res.status}).`;
        showDigikeyStatus(msg, true);
        return;
      }
      if (Array.isArray(data.bom_items)) {
        if (currentProject) currentProject.bom_items = data.bom_items;
        renderBOMTable(data.bom_items);
      }
      const warnSuffix =
        Array.isArray(data.warnings) && data.warnings.length > 0
          ? ` • ${data.warnings[0]}`
          : "";
      showDigikeyStatus(`Updated ${data.enriched_count || 0} part(s) via DigiKey.${warnSuffix}`);
    } catch (err) {
      showDigikeyStatus(err.message || "Network error querying DigiKey.", true);
    } finally {
      if (btnEnrichAllDigikey) btnEnrichAllDigikey.disabled = false;
    }
  }

  function renderHMCEquipmentList(equipment) {
    const items = Array.isArray(equipment) ? equipment : [];
    if (hmcEquipmentCountBadge) {
      hmcEquipmentCountBadge.textContent = `${items.length} TOOL${items.length === 1 ? "" : "S"} SYNCED`;
    }
    if (!hmcEquipmentList) return;
    if (items.length === 0) {
      hmcEquipmentList.innerHTML = `<li class="guide-empty-item">No synced equipment for this filter yet. Click "Sync Live HMC Shops" above.</li>`;
      return;
    }

    hmcEquipmentList.innerHTML = items
      .map((eq) => {
        const fac = String(eq.facility || "makerspace").toUpperCase();
        const cert = eq.required_cert
          ? `<span class="hmc-equipment-cert">${escapeHtml(eq.required_cert)}</span>`
          : "";
        return `
          <li class="hmc-equipment-card">
            <header>
              <span class="facility-badge">[${escapeHtml(fac)}]</span>
              <span class="source-tag in-stock">${escapeHtml(String(eq.status || "operational").toUpperCase())}</span>
            </header>
            <h4>${escapeHtml(eq.name)}</h4>
            ${cert}
          </li>
        `;
      })
      .join("");
  }

  async function loadHMCEquipment() {
    if (!hmcEquipmentList) return;
    const fac = facilitySelect?.value || "all";
    const url =
      fac && fac !== "all"
        ? `/api/integrations/hmc/equipment?facility=${encodeURIComponent(fac)}`
        : "/api/integrations/hmc/equipment";
    try {
      const res = await fetch(url, { headers: { Accept: "application/json" } });
      if (!res.ok) return;
      const list = await res.json();
      renderHMCEquipmentList(list);
    } catch (err) {
      console.warn("Could not load HMC equipment:", err);
    }
  }

  btnEnrichAllDigikey?.addEventListener("click", () => enrichBOMWithDigikey(null));

  btnSyncHmcShops?.addEventListener("click", async () => {
    if (btnSyncHmcShops) btnSyncHmcShops.disabled = true;
    if (hmcSyncStatus) {
      hmcSyncStatus.textContent = "Syncing live tools from make.hmc.edu & HMC Machine Shop...";
    }
    try {
      const res = await fetch("/api/integrations/hmc/sync", {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (hmcSyncStatus) {
          hmcSyncStatus.textContent = data.detail || `Sync failed (HTTP ${res.status}).`;
        }
        return;
      }
      renderHMCEquipmentList(data.equipment || []);
      await loadInventoryItems();
      const warn =
        Array.isArray(data.warnings) && data.warnings.length > 0
          ? ` (${data.warnings[0]})`
          : "";
      if (hmcSyncStatus) {
        hmcSyncStatus.textContent = `Synced ${data.synced_equipment_count || 0} tools & ${data.synced_inventory_count || 0} stock items.${warn}`;
      }
    } catch (err) {
      if (hmcSyncStatus) {
        hmcSyncStatus.textContent = err.message || "Network error syncing HMC shops.";
      }
    } finally {
      if (btnSyncHmcShops) btnSyncHmcShops.disabled = false;
    }
  });

  facilitySelect?.addEventListener("change", () => {
    loadHMCEquipment();
  });

  /* ==========================================================================
     11. CONVERSATIONAL REFINEMENT (CHAT)
     ========================================================================== */
  /* Plain-language explanation for each failure code; the raw code and
     detail are still shown underneath for honest debugging. */
  function friendlyErrorText(errorCode) {
    const code = String(errorCode || "").toUpperCase();
    if (code === "GEMINI_NOT_CONFIGURED") {
      return "Wally isn't connected to its AI service on this server right now. Your text is still in the box — try again later, or let the course staff know.";
    }
    if (code.includes("TIMEOUT") || code === "NETWORK_TIMEOUT") {
      return "Couldn't reach Wally — the connection dropped or took too long. Check your internet and press Retry; your text is still in the box.";
    }
    if (code === "GEMINI_UPSTREAM_ERROR" || code.startsWith("HTTP_5")) {
      return "Wally's AI service had a problem answering. This is usually temporary — press Retry in a moment.";
    }
    if (code === "PROJECT_INIT_FAILED") {
      return "Couldn't save a new project for this conversation. Press Retry; if it keeps failing, refresh the page.";
    }
    return "Something went wrong talking to Wally. Press Retry; your text is still in the box.";
  }

  function showChatError(errorCode, errorDetail) {
    if (!chatAlertBox || !chatAlertMessage) return;

    if (chatAlertTitle) {
      chatAlertTitle.textContent = "Wally couldn't answer";
    }
    chatAlertMessage.textContent = friendlyErrorText(errorCode);
    const detail = document.createElement("code");
    detail.className = "alert-detail";
    detail.textContent = `${errorCode}: ${errorDetail}`;
    chatAlertMessage.appendChild(document.createElement("br"));
    chatAlertMessage.appendChild(detail);
    chatAlertBox.removeAttribute("hidden");
    // Wait a frame so the chat section is un-hidden before scrolling to it.
    requestAnimationFrame(() => chatAlertBox.scrollIntoView({ behavior: "smooth", block: "nearest" }));

    if (chatStatusBadge) {
      chatStatusBadge.textContent = "[STATUS: ERROR]";
    }
    if (chatActionStatus) {
      chatActionStatus.textContent = "Wally couldn't answer — see the message above, then press Retry.";
    }
  }

  function hideChatError() {
    if (chatAlertBox) {
      chatAlertBox.setAttribute("hidden", "until-found");
    }
  }

  /* --------------------------------------------------------------------------
     Rich chat rendering: turns Markdown tables in assistant replies into real
     <table> elements. Everything is HTML-escaped before any markup is added.
     -------------------------------------------------------------------------- */
  const TABLE_SEPARATOR_RE = /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$/;

  function splitTableRow(line) {
    let row = line.trim();
    if (row.startsWith("|")) row = row.slice(1);
    if (row.endsWith("|")) row = row.slice(0, -1);
    return row.split("|").map((cell) => cell.trim());
  }

  function formatInline(escapedText) {
    // Supports **bold** and `code` on already-escaped text.
    return escapedText
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function formatTableCell(cell) {
    const key = cell.toLowerCase();
    if (key === "in_stock_on_campus") {
      return `<span class="source-tag in-stock">In stock on campus</span>`;
    }
    if (key === "external_purchase_needed") {
      return `<span class="source-tag external">Purchase needed</span>`;
    }
    return formatInline(escapeHtml(cell));
  }

  function renderMarkdownTable(lines) {
    const header = splitTableRow(lines[0]);
    const bodyRows = lines.slice(2).map(splitTableRow);
    const headHtml = header.map((h) => `<th scope="col">${formatInline(escapeHtml(h))}</th>`).join("");
    const bodyHtml = bodyRows
      .map((cells) => {
        const padded = header.map((_, i) => cells[i] ?? "");
        return `<tr>${padded
          .map((c, i) => (i === 0 ? `<td><strong>${formatTableCell(c)}</strong></td>` : `<td>${formatTableCell(c)}</td>`))
          .join("")}</tr>`;
      })
      .join("");
    return `<figure class="table-container chat-table"><table class="stark-table"><thead><tr>${headHtml}</tr></thead><tbody>${bodyHtml}</tbody></table></figure>`;
  }

  /* --------------------------------------------------------------------------
     JSON plan blocks: Gemini sometimes replies with a fenced ```json block
     containing a project plan. Convert it into readable plain text, one
     paragraph per step, before the rest of the rich rendering runs.
     -------------------------------------------------------------------------- */
  const JSON_FENCE_RE = /```(?:json)?\s*\n?([\s\S]*?)(?:```|$)/gi;

  function humanize(value) {
    return String(value ?? "")
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function planJsonToPlainText(plan) {
    const out = [];
    if (plan.title) out.push(`**${plan.title}**`);
    if (plan.description) out.push(plan.description);

    const steps = Array.isArray(plan.steps) ? plan.steps : [];
    steps.forEach((step, idx) => {
      const num = step.step_number ?? idx + 1;
      const heading = step.title ? `**Step ${num}: ${step.title}**` : `**Step ${num}**`;
      const body = step.instructions || step.description || "";
      const meta = [];
      if (step.facility) meta.push(`Facility: ${humanize(step.facility)}`);
      if (step.subsystem) meta.push(`Subsystem: ${humanize(step.subsystem)}`);
      out.push([heading, body, meta.join(" · ")].filter(Boolean).join("\n"));
    });

    return out.join("\n\n");
  }

  function convertJsonBlocks(text) {
    return String(text ?? "").replace(JSON_FENCE_RE, (match, inner) => {
      const trimmed = inner.trim();
      if (!trimmed.startsWith("{") && !trimmed.startsWith("[")) return match;
      try {
        const parsed = JSON.parse(trimmed);
        const plan = Array.isArray(parsed) ? { steps: parsed } : parsed;
        if (plan && (Array.isArray(plan.steps) || plan.title || plan.description)) {
          return `\n\n${planJsonToPlainText(plan)}\n\n`;
        }
      } catch (_) {
        /* not valid JSON (e.g. truncated) — fall through and strip the fence */
      }
      return `\n\n${trimmed}\n\n`;
    });
  }

  /* --------------------------------------------------------------------------
     Lists in chat replies: "1. ..." / "- ..." lines become <ol>/<ul> with
     spacing between items. Lines that follow an item (without a marker) are
     treated as the rest of that item. A bold lead-in ("**Title:** text") is
     shown as the item's title on its own line.
     -------------------------------------------------------------------------- */
  const CHAT_LIST_ITEM_RE = /^\s*(?:(\d{1,3})[.)]|[-*\u2022])\s+(.*)$/;
  const CHAT_LIST_LEAD_RE = /^\*\*(.+?)\*\*\s*:?\s*([\s\S]*)$/;

  function renderChatListItem(item) {
    const text = item.lines.join(" ").replace(/\s+/g, " ").trim();
    const valueAttr = item.number != null ? ` value="${item.number}"` : "";
    const lead = CHAT_LIST_LEAD_RE.exec(text);
    if (lead && lead[2]) {
      const title = lead[1].replace(/:\s*$/, "");
      return `<li${valueAttr}><strong class="chat-list-lead">${formatInline(escapeHtml(title))}</strong>${formatInline(escapeHtml(lead[2]))}</li>`;
    }
    return `<li${valueAttr}>${formatInline(escapeHtml(text))}</li>`;
  }

  function renderChatBlock(block) {
    const out = [];
    let textLines = [];
    let list = null; // { ordered, items: [{ number, lines }] }

    const flushPara = () => {
      const para = textLines.join("\n").trim();
      textLines = [];
      if (para) out.push(`<p class="chat-text">${formatInline(escapeHtml(para))}</p>`);
    };
    const flushList = () => {
      if (!list) return;
      const tag = list.ordered ? "ol" : "ul";
      out.push(`<${tag} class="chat-list">${list.items.map(renderChatListItem).join("")}</${tag}>`);
      list = null;
    };

    block.split("\n").forEach((line) => {
      const m = CHAT_LIST_ITEM_RE.exec(line);
      if (m) {
        const ordered = m[1] != null;
        if (!list || list.ordered !== ordered) {
          flushPara();
          flushList();
          list = { ordered, items: [] };
        }
        list.items.push({ number: ordered ? Number(m[1]) : null, lines: [m[2]] });
      } else if (list && line.trim()) {
        // Continuation of the current list item.
        list.items[list.items.length - 1].lines.push(line.trim());
      } else {
        flushList();
        textLines.push(line);
      }
    });
    flushPara();
    flushList();
    return out.join("");
  }

  function renderRichChatText(text) {
    const lines = convertJsonBlocks(text).split("\n");
    const parts = [];
    let textBuffer = [];

    const flushText = () => {
      const joined = textBuffer.join("\n").trim();
      textBuffer = [];
      if (!joined) return;
      // One chunk per blank-line-separated block; lists inside a chunk become real lists.
      joined
        .split(/\n\s*\n+/)
        .map((para) => para.replace(/^\s*\n|\s+$/g, ""))
        .filter(Boolean)
        .forEach((para) => parts.push(renderChatBlock(para)));
    };

    for (let i = 0; i < lines.length; i++) {
      const isTableStart =
        lines[i].trim().startsWith("|") &&
        i + 1 < lines.length &&
        TABLE_SEPARATOR_RE.test(lines[i + 1].trim());

      const headingMatch = !isTableStart && /^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$/.exec(lines[i]);
      if (headingMatch) {
        flushText();
        parts.push(`<p class="chat-text chat-heading"><strong>${formatInline(escapeHtml(headingMatch[1]))}</strong></p>`);
        continue;
      }

      if (!isTableStart) {
        textBuffer.push(lines[i]);
        continue;
      }

      const tableLines = [lines[i], lines[i + 1]];
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        tableLines.push(lines[i]);
        i++;
      }
      i--; // compensate for loop increment

      flushText();
      parts.push(renderMarkdownTable(tableLines));
    }
    flushText();

    return parts.join("") || `<p class="chat-text"></p>`;
  }

  function appendChatMessage(role, text, options = {}) {
    if (!chatThreadList) return null;
    const isUser = role === "user";
    const { messageId = null, isInherited = false, skipScroll = false } = options;

    const li = document.createElement("li");
    li.className = `chat-message ${isUser ? "chat-user" : "chat-model"}${isInherited ? " chat-message-inherited" : ""}`;
    if (messageId != null) {
      li.dataset.messageId = String(messageId);
    }

    const authorLabel = isUser ? "[YOU]" : "[WALLY]";
    const timeLabel = formatTime();
    const inheritedTagHtml = isInherited ? `<span class="chat-inherited-tag">[INHERITED]</span>` : "";

    li.innerHTML = `
      <article class="chat-bubble">
        <header class="chat-meta">
          ${isUser ? "" : `<img class="chat-avatar" src="${WALLY_FACE}" alt="" width="28" height="28">`}
          <strong class="chat-author">${escapeHtml(authorLabel)}</strong>
          <time class="chat-time">${escapeHtml(timeLabel)}</time>
          ${inheritedTagHtml}
        </header>
        ${isUser ? `<p class="chat-text">${escapeHtml(text)}</p>` : renderRichChatText(text)}
      </article>
    `;

    if (messageId != null) {
      attachForkButtonToMessageEl(li, messageId);
    }

    chatThreadList.appendChild(li);
    if (!skipScroll) {
      li.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    return li;
  }

  async function handleChatSubmit() {
    const message = (chatInput?.value || "").trim();
    if (!message) return;

    hideChatError();
    lastFailedChatPayload = message;

    // Stage 1 Entry: Initial idea kicks off clarifying Discovery Interview
    if (!currentProjectId && workspaceStage === "welcome") {
      await startDiscoveryForIdea(message);
      return;
    }

    // Discovery stage chat messages append as extra clarified constraints
    if (workspaceStage === "discovery") {
      discoveryChatAnswers.push(message);
      appendChatMessage("user", message);
      if (chatInput) chatInput.value = "";
      if (chatActionStatus) {
        chatActionStatus.textContent =
          "Added to your project vision — click 'Generate Full Plan' above when ready!";
      }
      return;
    }

    const isGuestChat = !currentProjectId && !currentUser;
    if (!currentProjectId && !isGuestChat) {
      try {
        const studentId = currentUser?.id;
        if (!studentId) return;
        const createRes = await fetch("/api/projects", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({
            title:
              currentProject?.title ||
              message.split(/[.:;\n]/)[0].trim().slice(0, 60) ||
              "Hardware Project",
            description: currentProject?.description || message,
            student_id: studentId,
          }),
        });
        if (createRes.ok) {
          const newProj = await createRes.json();
          currentProjectId = newProj.id;
          currentProject = newProj;
          upsertProjectInSidebar(newProj);
          if (topbarProjectTitle) topbarProjectTitle.textContent = newProj.title;
        } else {
          showChatError("PROJECT_INIT_FAILED", "Could not create a project for this conversation.");
          return;
        }
      } catch (e) {
        showChatError("NETWORK_TIMEOUT", "Could not connect to project server.");
        return;
      }
    }

    if (currentProjectId && !activeThreadId) {
      try {
        const tRes = await fetch(`/api/projects/${currentProjectId}/threads`, {
          headers: { Accept: "application/json" },
          credentials: "same-origin",
        });
        if (tRes.ok) {
          const tList = await tRes.json();
          if (Array.isArray(tList) && tList.length > 0) {
            projectThreads = tList;
            activeThread = tList[0];
            activeThreadId = tList[0].id;
            renderBranchBar();
          }
        }
      } catch (err) {
        console.warn("Could not initialize chat thread:", err);
      }
    }

    const userBubbleLi = appendChatMessage("user", message);
    if (chatInput) chatInput.value = "";

    if (btnSendChat) btnSendChat.disabled = true;
    if (chatProgress) chatProgress.removeAttribute("hidden");

    const steps = getFilteredBuildSteps();
    const activeStep =
      workspaceStage === "build" && Array.isArray(steps)
        ? steps[currentStepOrder - 1] || null
        : null;
    const stepLabelNum = activeStep?.step_order || currentStepOrder;
    const loaderLabel = activeStep
      ? `Analyzing Step ${stepLabelNum}: ${activeStep.title}`
      : "Generating response";

    const chatLoader = createThinkingLoader(loaderLabel, "inline", "pensive");
    const chatLoaderItem = document.createElement("li");
    chatLoaderItem.className = "chat-message chat-model chat-thinking";
    chatLoaderItem.appendChild(chatLoader.el);
    if (chatThreadList) {
      chatThreadList.appendChild(chatLoaderItem);
      chatLoaderItem.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    if (chatStatusBadge) chatStatusBadge.textContent = "[STATUS: THINKING...]";
    if (chatActionStatus) chatActionStatus.textContent = "Wally is thinking...";

    try {
      const useThreadApi = Boolean(activeThreadId) && !isGuestChat;
      const endpoint = isGuestChat
        ? "/api/projects/guest-chat"
        : useThreadApi
        ? `/api/threads/${activeThreadId}/messages`
        : `/api/projects/${currentProjectId}/chat`;
      const chatPayload = isGuestChat
        ? {
            title: currentProject?.title || "Hardware Prototype",
            description: currentProject?.description || message,
            steps: Array.isArray(cachedSteps) ? cachedSteps : [],
            active_step_order: activeStep ? Number(activeStep.step_order || currentStepOrder) : null,
            message,
            history: chatHistory,
          }
        : useThreadApi
        ? { message }
        : { message, history: chatHistory };
      if (!isGuestChat && activeStep && Number.isInteger(Number(activeStep.id))) {
        chatPayload.step_id = Number(activeStep.id);
      }

      const response = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify(chatPayload),
      });

      if (response.ok) {
        const data = await response.json();
        chatLoader.stop();
        chatLoaderItem.remove();
        const reply = data.reply || "";
        chatHistory.push({ role: "user", content: message });
        chatHistory.push({ role: "model", content: reply });

        if (useThreadApi) {
          attachForkButtonToMessageEl(userBubbleLi, data.user_message?.id);
          appendChatMessage("model", reply, { messageId: data.assistant_message?.id });
          if (data.thread) {
            activeThread = data.thread;
            const tIdx = projectThreads.findIndex((t) => t.id === data.thread.id);
            if (tIdx >= 0) projectThreads[tIdx] = data.thread;
            renderBranchBar();
          }
        } else {
          appendChatMessage("model", reply);
        }

        if (chatStatusBadge) {
          chatStatusBadge.textContent = activeStep
            ? `[SCOPED TO STEP ${activeStep.step_order || currentStepOrder}]`
            : "[STATUS: READY]";
        }
        if (chatActionStatus) chatActionStatus.textContent = "Query answered. Ready for follow-up.";
        hideChatError();
      } else {
        const errPayload = await response.json().catch(() => ({}));
        const errCode = errPayload.error || `HTTP_${response.status}`;
        const errMsg = errPayload.message || response.statusText || "Chat request failed.";
        showChatError(errCode, errMsg);
      }
    } catch (networkErr) {
      showChatError("NETWORK_TIMEOUT", networkErr.message || "Please retry sending message.");
    } finally {
      chatLoader.stop();
      chatLoaderItem.remove();
      if (btnSendChat) btnSendChat.disabled = false;
      if (chatProgress) chatProgress.setAttribute("hidden", "until-found");
    }
  }

  btnSendChat?.addEventListener("click", handleChatSubmit);
  chatForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    handleChatSubmit();
  });

  // Support Enter-to-send (Shift+Enter for newline) in ChatGPT prompt bar
  chatInput?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleChatSubmit();
    }
  });

  btnRetryChat?.addEventListener("click", () => {
    if (lastFailedChatPayload && chatInput) {
      chatInput.value = lastFailedChatPayload;
      handleChatSubmit();
    }
  });

  /* ==========================================================================
     12. STEP COMPLETION
     ========================================================================== */
  stepsList?.addEventListener("click", async (e) => {
    const jumpBtn = e.target.closest(".btn-jump-step");
    if (jumpBtn) {
      const targetOrder = parseInt(jumpBtn.dataset.stepOrder, 10) || 1;
      setBuildStepScope("all", { render: false });
      currentStepOrder = targetOrder;
      setWorkspaceStage("build");
      await persistCurrentStepOrder(currentStepOrder);
      return;
    }

    const toggleBtn = e.target.closest(".btn-toggle-step");
    if (toggleBtn) {
      const stepId = toggleBtn.dataset.stepId;
      const isCurrentlyCompleted = toggleBtn.dataset.completed === "true";
      const matching = (cachedSteps || []).find((s) => String(s.id) === String(stepId));
      if (matching) {
        await setStepCompleted(matching, !isCurrentlyCompleted);
      }
      return;
    }
  });

  stepsList?.addEventListener("change", async (e) => {
    const assignSelect = e.target.closest(".step-card-assign-select");
    if (!assignSelect) return;
    const stepId = assignSelect.dataset.stepId;
    const rawVal = assignSelect.value;
    const assignedToUserId = rawVal ? parseInt(rawVal, 10) : null;
    await assignStepOwner(stepId, assignedToUserId);
  });

  /* ==========================================================================
     14. CAMPUS STOCKROOM INVENTORY & BATCH CSV
     ========================================================================== */
  async function loadInventoryItems() {
    const gridList = document.getElementById("inventory-grid-list");
    if (!gridList) return;

    const query = (inventorySearch?.value || "").trim();
    const facility = facilitySelect?.value || "all";

    let url = "/api/inventory?";
    if (facility && facility !== "all") {
      url += `facility=${encodeURIComponent(facility)}&`;
    }
    if (query) {
      url += `search=${encodeURIComponent(query)}&`;
    }

    try {
      const res = await fetch(url);
      if (!res.ok) return;

      const items = await res.json();
      if (!Array.isArray(items) || items.length === 0) {
        gridList.innerHTML = `
          <li class="inventory-item-card">
            <article class="stock-card">
              <h3 class="stock-title">No Matching Inventory Items Found</h3>
              <p class="stock-location">Adjust search terms or facility filter above, or import via CSV below.</p>
            </article>
          </li>
        `;
        return;
      }

      gridList.innerHTML = "";
      items.forEach((item) => {
        const facilityKey = (item.facility || "machine_shop").toLowerCase();
        const li = document.createElement("li");
        li.className = "inventory-item-card";
        li.dataset.facility = facilityKey;

        li.innerHTML = `
          <article class="stock-card">
            <header class="stock-header">
              <span class="facility-badge">[${escapeHtml(facilityKey.toUpperCase())}]</span>
              <code class="stock-sku">SKU: ${escapeHtml(item.sku)}</code>
            </header>
            <h3 class="stock-title">${escapeHtml(item.name)}</h3>
            <p class="stock-location">
              LOCATION: <kbd>${escapeHtml(item.location || "UNASSIGNED")}</kbd> &bull; CATEGORY: <strong>${escapeHtml(item.category || "General")}</strong>
            </p>
            <footer class="stock-footer">
              <span class="stock-count">AVAILABLE: <strong>${item.quantity}</strong> ${escapeHtml(item.unit || "pcs")}</span>
              <span class="source-tag ${item.quantity > 0 ? "in-stock" : "out-of-stock"}">[${item.quantity > 0 ? "ON_HAND" : "DEPLETED"}]</span>
              <button type="button" class="btn-adjust-qty" data-item-id="${item.id}" data-current-qty="${item.quantity}" data-delta="1">+1</button>
              <button type="button" class="btn-adjust-qty" data-item-id="${item.id}" data-current-qty="${item.quantity}" data-delta="-1">-1</button>
            </footer>
          </article>
        `;
        gridList.appendChild(li);
      });
    } catch (err) {
      console.warn("Could not load inventory:", err);
    }
  }

  inventorySearch?.addEventListener("input", () => {
    loadInventoryItems();
  });
  facilitySelect?.addEventListener("change", () => {
    loadInventoryItems();
  });

  const inventoryGridList = document.getElementById("inventory-grid-list");
  inventoryGridList?.addEventListener("click", async (e) => {
    const btn = e.target.closest(".btn-adjust-qty");
    if (!btn) return;
    const itemId = btn.dataset.itemId;
    const currentQty = parseInt(btn.dataset.currentQty, 10) || 0;
    const delta = parseInt(btn.dataset.delta, 10) || 0;
    const newQty = Math.max(0, currentQty + delta);

    try {
      const res = await fetch(`/api/inventory/${itemId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quantity: newQty }),
      });
      if (res.ok) {
        loadInventoryItems();
      }
    } catch (err) {
      console.warn("Could not adjust inventory quantity:", err);
    }
  });

  const btnUploadCsv = document.getElementById("btn-upload-csv");
  const csvTextInput = document.getElementById("csv-text-input");
  const csvUploadStatus = document.getElementById("csv-upload-status");

  btnUploadCsv?.addEventListener("click", async () => {
    const csvContent = (csvTextInput?.value || "").trim();
    if (!csvContent) {
      if (csvUploadStatus) csvUploadStatus.textContent = "Paste CSV rows (with the header line) into the box first.";
      csvTextInput?.focus();
      return;
    }

    if (csvUploadStatus) {
      csvUploadStatus.textContent = "Parsing and syncing CSV records into PostgreSQL...";
    }

    try {
      const res = await fetch("/api/inventory/upload-csv", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(csvContent),
      });

      if (res.ok) {
        const summary = await res.json();
        const errs = Array.isArray(summary.errors) ? summary.errors : [];
        const msg =
          errs.length > 0
            ? `Imported ${summary.imported_count} records; ${errs.length} row(s) skipped: ${errs.slice(0, 3).join(" • ")}${errs.length > 3 ? " …" : ""}`
            : `Imported ${summary.imported_count} inventory records.`;
        if (csvUploadStatus) csvUploadStatus.textContent = msg;
        loadInventoryItems();
      } else {
        const err = await res.json().catch(() => ({}));
        if (csvUploadStatus) {
          csvUploadStatus.textContent = `CSV upload failed: ${err.detail || res.statusText}. Check the header row and try again.`;
        }
      }
    } catch (err) {
      if (csvUploadStatus) {
        csvUploadStatus.textContent = "Couldn't reach the server to upload the CSV. Check your connection and try again.";
      }
    }
  });

  /* ==========================================================================
     15. CLASSMATE CAD 3D TOOL INTEGRATION HARNESS
     ========================================================================== */
  const btnCheckCadStatus = document.getElementById("btn-check-cad-status");
  const btnExportCadStub = document.getElementById("btn-export-cad-stub");
  const cadTelemetryStatus = document.getElementById("cad-telemetry-status");
  const cadPromptText = document.getElementById("cad-prompt-text");
  const cadActionStatus = document.getElementById("cad-action-status");

  btnCheckCadStatus?.addEventListener("click", async () => {
    if (cadActionStatus) cadActionStatus.textContent = "Checking the viewer connection...";
    try {
      const res = await fetch("/api/integrations/cad/status");
      if (res.ok) {
        const status = await res.json();
        if (cadTelemetryStatus) {
          cadTelemetryStatus.textContent = `[BRIDGE_STATUS: ${status.status.toUpperCase()} • VERSION: ${status.bridge_version.toUpperCase()} • FORMATS: ${status.supported_formats.join(",").toUpperCase()}]`;
        }
        if (cadPromptText) {
          cadPromptText.textContent = "No 3D model loaded yet — the classmate CAD tool isn't connected.";
        }
        if (cadActionStatus) {
          cadActionStatus.textContent = `Placeholder bridge is up (${status.status}). No CAD tool is connected yet.`;
        }
      }
    } catch (err) {
      if (cadActionStatus) cadActionStatus.textContent = "CAD bridge query failed: " + err.message;
    }
  });

  btnExportCadStub?.addEventListener("click", async () => {
    if (cadActionStatus) cadActionStatus.textContent = "Sending a test export...";
    try {
      const res = await fetch("/api/integrations/cad/export-stl-stub", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: currentProjectId || 1,
          part_name: topbarProjectTitle?.textContent?.trim() || "Chassis Blank",
          format: "stl",
        }),
      });
      if (res.ok) {
        const data = await res.json();
        if (cadPromptText) {
          cadPromptText.textContent = "No 3D model loaded yet — the classmate CAD tool isn't connected.";
        }
        if (cadActionStatus) {
          cadActionStatus.textContent = `Test export ${data.job_id} accepted by the placeholder bridge. No real file is produced until the CAD tool is connected.`;
        }
      }
    } catch (err) {
      if (cadActionStatus) cadActionStatus.textContent = "CAD export failed: " + err.message;
    }
  });

  /* ==========================================================================
     15B. HIGHLIGHT-TO-ASK FLOATING POPOVER (CHATGPT-STYLE QUOTING)
     ========================================================================== */
  const centerResponseFrame = document.getElementById("center-response-frame");
  const highlightPopover = document.getElementById("highlight-ask-popover");
  const btnHighlightAsk = document.getElementById("btn-highlight-ask");
  let activeHighlightText = "";

  function hideHighlightPopover() {
    if (highlightPopover) {
      highlightPopover.hidden = true;
    }
    activeHighlightText = "";
  }

  function updateHighlightPopover() {
    if (!highlightPopover || !centerResponseFrame) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || sel.rangeCount === 0) {
      hideHighlightPopover();
      return;
    }

    const rawText = sel.toString().replace(/\s+/g, " ").trim();
    if (rawText.length < 3) {
      hideHighlightPopover();
      return;
    }

    const range = sel.getRangeAt(0);
    const common = range.commonAncestorContainer;
    const ancestorEl = common.nodeType === Node.ELEMENT_NODE ? common : common.parentElement;
    if (!ancestorEl || !centerResponseFrame.contains(ancestorEl)) {
      hideHighlightPopover();
      return;
    }
    if (ancestorEl.closest("input, textarea, button")) {
      hideHighlightPopover();
      return;
    }

    const rect = range.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) {
      hideHighlightPopover();
      return;
    }

    activeHighlightText = rawText.length > 260 ? rawText.slice(0, 257) + "..." : rawText;
    highlightPopover.hidden = false;

    const popWidth = highlightPopover.offsetWidth || 120;
    const popHeight = highlightPopover.offsetHeight || 38;
    const left = Math.min(
      Math.max(12, rect.left + rect.width / 2 - popWidth / 2),
      window.innerWidth - popWidth - 12
    );
    const top = Math.max(12, rect.top - popHeight - 8);

    highlightPopover.style.left = `${left}px`;
    highlightPopover.style.top = `${top}px`;
  }

  centerResponseFrame?.addEventListener("mouseup", () => {
    window.setTimeout(updateHighlightPopover, 10);
  });
  centerResponseFrame?.addEventListener("touchend", () => {
    window.setTimeout(updateHighlightPopover, 40);
  });
  centerResponseFrame?.addEventListener("keyup", updateHighlightPopover);
  centerResponseFrame?.addEventListener("scroll", hideHighlightPopover, { passive: true });

  document.addEventListener("mousedown", (e) => {
    if (highlightPopover && !highlightPopover.hidden && !highlightPopover.contains(e.target)) {
      hideHighlightPopover();
    }
  });

  // Escape closes the top-most transient layer: popover, then tools drawer,
  // then the overlay sidebar on small screens. Native <dialog>s handle their own.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || document.querySelector("dialog[open]")) return;
    if (highlightPopover && !highlightPopover.hidden) {
      hideHighlightPopover();
      return;
    }
    if (rightToolsDrawer && !rightToolsDrawer.classList.contains("is-collapsed")) {
      setRightDrawerOpen(false);
      btnToggleRightDrawer?.focus();
      return;
    }
    if (window.innerWidth < 960 && projectsSidebar && !projectsSidebar.classList.contains("is-collapsed")) {
      setSidebarOpen(false);
      btnToggleSidebar?.focus();
    }
  });

  btnHighlightAsk?.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (!activeHighlightText || !chatInput) return;

    const quotePrefix = `Regarding: "${activeHighlightText}"\n\n`;
    const existing = chatInput.value.trim();
    chatInput.value = existing ? `${quotePrefix}${existing}` : quotePrefix;
    chatInput.style.height = "auto";
    chatInput.style.height = `${Math.min(chatInput.scrollHeight, 140)}px`;
    chatInput.focus();
    chatInput.setSelectionRange(chatInput.value.length, chatInput.value.length);

    window.getSelection()?.removeAllRanges();
    hideHighlightPopover();
    if (chatActionStatus) {
      chatActionStatus.textContent = "Quoted selection — type your question and press Send.";
    }
  });

  /* ==========================================================================
     16. DOMContentLoaded INITIALIZATION (ZERO LLM CALLS)
     ========================================================================== */
  /* --------------------------------------------------------------------------
     Meet Wally intro: static dialog, shown once per browser (no LLM call).
     -------------------------------------------------------------------------- */
  const WALLY_INTRO_KEY = "wally-intro-seen-v1";
  const wallyIntroModal = document.getElementById("wally-intro-modal");

  function openWallyIntro() {
    if (!wallyIntroModal) return;
    if (typeof wallyIntroModal.showModal === "function") {
      if (!wallyIntroModal.open) wallyIntroModal.showModal();
    } else {
      wallyIntroModal.setAttribute("open", "");
    }
  }

  wallyIntroModal?.addEventListener("close", () => {
    try {
      localStorage.setItem(WALLY_INTRO_KEY, "1");
    } catch (_) {
      /* storage blocked: intro may show again next visit, which is harmless */
    }
    chatInput?.focus();
  });
  // Clicking the dimmed backdrop also closes the intro.
  wallyIntroModal?.addEventListener("click", (e) => {
    if (e.target === wallyIntroModal) wallyIntroModal.close();
  });
  document.getElementById("btn-meet-wally")?.addEventListener("click", openWallyIntro);

  function maybeShowWallyIntro() {
    let seen = false;
    try {
      seen = localStorage.getItem(WALLY_INTRO_KEY) === "1";
    } catch (_) {
      seen = false;
    }
    if (!seen) openWallyIntro();
  }

  document.addEventListener("DOMContentLoaded", () => {
    // STRICT DIRECTIVE: Only invoke static relational / health endpoint
    checkBackendHealth();
    loadCurrentUser();
    maybeShowWallyIntro();
  });
})();
