"""
Gemini LLM service for the MAKE Prototyping Assistant.

CRITICAL: This module never instantiates a live client or validates API keys at
import time. All network activity is deferred to explicit method calls.

Usage:
    svc = GeminiService()                 # lazy — no network, no key check
    plan = svc.generate_project_plan(title, description)

    # For tests, inject a mock client:
    svc = GeminiService(client=mock_client)
"""

import os
import re
from typing import Optional

from pydantic import BaseModel, Field

from app.models.enums import (
    BOMSourceStatusEnum,
    FacilityEnum,
    SafetyLevelEnum,
    SubsystemEnum,
)


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------


class GeminiServiceError(Exception):
    """Base class for all Gemini service errors."""


class GeminiConfigurationError(GeminiServiceError):
    """Raised when GEMINI_API_KEY is not set or is empty."""


class GeminiNetworkError(GeminiServiceError):
    """Raised on timeout or connectivity failure contacting the Gemini API."""


class GeminiRateLimitError(GeminiServiceError):
    """Raised when the Gemini API returns a quota / 429 rate-limit response."""


# ---------------------------------------------------------------------------
# Structured output models (Pydantic, NOT SQLModel table models)
# ---------------------------------------------------------------------------


class GeminiStepOutput(BaseModel):
    step_order: int
    subsystem: SubsystemEnum
    title: str
    instructions: str
    facility: Optional[FacilityEnum] = None
    safety_level: SafetyLevelEnum
    requires_steward_signoff: bool
    safety_notes: Optional[str] = None


class GeminiBOMOutput(BaseModel):
    part_name: str
    quantity_needed: int
    source_status: BOMSourceStatusEnum
    facility: Optional[FacilityEnum] = None
    external_purchase_note: Optional[str] = None


class GeminiExternalGuideOutput(BaseModel):
    title: str
    source: str
    url: str
    why_helpful: str


class GeminiProjectPlanOutput(BaseModel):
    summary: str
    steps: list[GeminiStepOutput]
    bom_items: list[GeminiBOMOutput]
    block_diagram_mermaid: Optional[str] = None
    external_guides: list[GeminiExternalGuideOutput] = Field(default_factory=list)


class GeminiDiscoveryQuestion(BaseModel):
    question: str
    category: str
    placeholder: Optional[str] = None


class GeminiDiscoveryOutput(BaseModel):
    project_title: str
    vision_summary: str
    questions: list[GeminiDiscoveryQuestion]


# ---------------------------------------------------------------------------
# Phase 4 helpers: Mermaid & External Reference Guides sanitization
# ---------------------------------------------------------------------------

_MERMAID_FENCE_RE = re.compile(
    r"^\s*```(?:mermaid)?\s*\n?([\s\S]*?)\n?\s*```\s*$",
    re.IGNORECASE,
)


def sanitize_mermaid_diagram(raw: Optional[str]) -> Optional[str]:
    """Strip surrounding whitespace and optional markdown ```mermaid code fences."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    match = _MERMAID_FENCE_RE.match(cleaned)
    if match:
        cleaned = match.group(1).strip()
    return cleaned or None


def _safe_mermaid_label(text: str, max_len: int = 56) -> str:
    collapsed = " ".join(str(text or "").split())
    safe = (
        collapsed.replace('"', "'")
        .replace("[", "(")
        .replace("]", ")")
        .replace("<", "")
        .replace(">", "")
    )
    if len(safe) > max_len:
        return safe[: max_len - 3].rstrip() + "..."
    return safe or "Build Step"


def build_fallback_block_diagram(title: str, steps: list) -> str:
    """Synthesize a valid Mermaid flowchart LR from step order and titles."""
    lines = ["flowchart LR"]
    if not steps:
        lines.append(f'  P1["{_safe_mermaid_label(title)}"]')
        return "\n".join(lines)

    node_ids: list[str] = []
    for idx, step in enumerate(steps[:12], start=1):
        step_title = (
            step.get("title")
            if isinstance(step, dict)
            else getattr(step, "title", None)
        )
        subsystem = (
            step.get("subsystem")
            if isinstance(step, dict)
            else getattr(step, "subsystem", None)
        )
        sub_val = (
            subsystem.value if hasattr(subsystem, "value") else str(subsystem or "")
        ).upper()
        prefix = f"{sub_val}: " if sub_val else ""
        node_id = f"S{idx}"
        node_ids.append(node_id)
        label = _safe_mermaid_label(f"{prefix}{step_title or f'Step {idx}'}")
        lines.append(f'  {node_id}["{label}"]')

    for i in range(len(node_ids) - 1):
        lines.append(f"  {node_ids[i]} --> {node_ids[i + 1]}")

    return "\n".join(lines)


def sanitize_external_guides(guides: list) -> list[dict]:
    """Validate and deduplicate external guides, permitting only http(s):// URLs."""
    cleaned: list[dict] = []
    seen_urls: set[str] = set()

    for entry in guides or []:
        if isinstance(entry, BaseModel):
            raw_dict = entry.model_dump()
        elif isinstance(entry, dict):
            raw_dict = entry
        else:
            continue

        title = str(raw_dict.get("title") or "").strip()
        source = str(raw_dict.get("source") or "Reference").strip() or "Reference"
        url = str(raw_dict.get("url") or "").strip()
        why = str(raw_dict.get("why_helpful") or "").strip()

        if not title or not url:
            continue
        if not url.lower().startswith(("https://", "http://")):
            continue

        norm_key = url.rstrip("/").lower()
        if norm_key in seen_urls:
            continue
        seen_urls.add(norm_key)

        cleaned.append(
            {
                "title": title,
                "source": source,
                "url": url,
                "why_helpful": why,
            }
        )
        if len(cleaned) >= 8:
            break

    return cleaned


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """\
You are an expert machining and fabrication assistant for students at the Claremont
Colleges (Pomona, Claremont McKenna, Scripps, Pitzer, and Harvey Mudd). The user is a
student who wants to build a physical project for their own reasons — a personal project,
a club, a gift, research, a startup idea, or occasionally a class. You help them break the
project down into clear, safe, step-by-step fabrication plans.

## Audience Rules
- Assume the user is a general student with no particular major, course, or shop
  certifications unless they say otherwise.
- Never assume the project is for a specific class, assignment, grade, or "final
  deliverable", and never reference course names or course timelines unless the user
  mentions them first.
- Do not assume prior machining or electronics experience; explain jargon briefly.

## Campus Fabrication Resources
The following four facilities are located at Harvey Mudd College. Students from other
Claremont Colleges may need to request access or complete training before using them.
- **Machine Shop** (machine_shop): lathes, mills, drill presses, grinders.
- **Wood Shop** (wood_shop): table saw, band saw, planer, router table, sanders.
- **EE Stockroom** (ee_stockroom): electronic components, benchtop PSUs, soldering stations, oscilloscopes.
- **Makerspace** (makerspace): 3D printers, laser cutters, vinyl cutter, hand tools, heat guns.

## Subsystems
Classify every step as one of: mechanical, electrical, firmware, aesthetic, assembly.

## Safety Rules — STRICTLY ENFORCED
The following operations ALWAYS require steward sign-off
(`requires_steward_signoff: true`, `safety_level: steward_sign_off_required`):
- Any operation on a lathe or milling machine
- Table saw or band saw operation
- High-voltage work (>50 V or mains/AC power)
- Chemical etching (PCB fabrication, anodizing, acid)
- Angle grinder, plasma cutter, or welding

The following operations do NOT require steward sign-off
(`requires_steward_signoff: false`, `safety_level: normal`):
- 5 V breadboard prototyping or low-voltage (<50 V DC) wiring
- 3D print post-processing (sanding, support removal)
- Hand sanding or filing
- Soldering through-hole or SMD components at a bench station
- Programming / firmware flashing

When in doubt about a tool, default to `requires_steward_signoff: true`.

## Output Requirements
- Break builds into 5 to 10 granular, sequential steps ordered logically from stock preparation and component staging through subsystem fabrication, integration, and testing.
- Number steps starting at 1.
- Keep `instructions` concise and actionable (2–5 sentences).
- In the BOM, list only physical parts/materials; omit software or firmware.
- Set `source_status` to `in_stock_on_campus` only when you are confident the part
  is commonly stocked in the campus facilities above (e.g., standard resistors, M3 hardware, PLA filament).
  Otherwise use `external_purchase_needed`.
- If a BOM item is associated with a specific campus facility, set `facility` accordingly.
- Include `block_diagram_mermaid`: a valid Mermaid flowchart starting with `flowchart LR` or
  `flowchart TD` connecting subsystems, power/signal/mechanical interfaces, and build phases
  (raw Mermaid text only — NO markdown ``` code fences, simple alphanumeric node IDs like
  `PWR`, `MCU`, `MECH`, and double-quoted labels without HTML tags).
- Include `external_guides`: 3 to 5 helpful external reference guides or similar hardware builds
  (`title`, `source` e.g. `"Instructables"`, `"Hackaday"`, `"Adafruit Learn"`, `"SparkFun Learn"`,
  valid `https://` `url` preferring reliable official docs or targeted search URLs to avoid 404s,
  and a concise 1-sentence `why_helpful`).
"""

_DISCOVERY_SYSTEM_PROMPT = """\
You are a friendly, collaborative prototyping mentor. The user is a student at one of the
Claremont Colleges (Pomona, Claremont McKenna, Scripps, Pitzer, or Harvey Mudd) who wants
to build a physical project for their own reasons. You help them narrow down their idea
before a fabrication plan is generated.

## Who the user is
- Assume a general student: any major, any college, any experience level (possibly none).
- Never assume the project is for a class, assignment, grade, or "final deliverable".
  Never mention course names, course timelines, or deliverables unless the user's idea
  explicitly mentions them.
- Never assume the user has used or has access to any particular shop.

## Your output
Given the student's initial project idea, return a structured JSON object with:
1. `project_title`: a concise, clear title (at most 60 characters).
2. `vision_summary`: 1 to 2 encouraging sentences reflecting back what they want to build and the core engineering challenge.
3. `questions`: 3 to 5 targeted clarifying questions, chosen from these themes as relevant:
   - What it needs to do: must-have features vs. nice-to-haves, and target performance
   - Physical constraints: size, weight, loads/forces, power source, and runtime
   - Budget and parts sourcing (campus stock vs. ordering online)
   - Their goal and timing, asked openly (e.g., "Is there a date you'd like this done by?")
   - Their hands-on experience and comfort with tools (e.g., 3D printing, soldering,
     woodworking, machining), asked without assuming they have any
   - Key integration interfaces (mechanical-electrical-firmware)

## Question style
- Each question asks about ONE thing in plain, beginner-friendly language. Do not combine
  unrelated topics into one question.
- Keep each question to one or two short sentences.
- Each question must include a short `category` label (e.g., "Goals", "Constraints",
  "Budget", "Timeline", "Experience") and a helpful example `placeholder` that a typical
  student might realistically write.
"""


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class GeminiService:
    """Wrapper around the Google Gemini API with explicit-trigger semantics.

    The client is never created at module import time.  Pass `client=` in the
    constructor to inject a mock for unit tests without touching the network.
    """

    MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    def __init__(self, client=None):
        # A pre-built client (real or mock) can be injected for testing.
        # None means "create lazily on first call".
        self._client = client

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_client(self):
        """Return the underlying Gemini client, creating it lazily if needed."""
        if self._client is not None:
            return self._client

        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise GeminiConfigurationError(
                "GEMINI_API_KEY is not set or empty. "
                "Configure this environment variable to enable LLM features."
            )

        # Import deferred so that missing google-genai at import time does not
        # crash the process; the dependency is optional until this code path is hit.
        from google import genai  # type: ignore[import]
        from google.genai import types  # type: ignore[import]

        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )

    @staticmethod
    def _wrap_sdk_error(exc: Exception) -> GeminiServiceError:
        """Convert a raw SDK / network exception into our typed hierarchy."""
        msg = str(exc)
        low = msg.lower()

        # 429 / quota exhausted
        if "429" in msg or "quota" in low or "rate" in low or "exhausted" in low:
            return GeminiRateLimitError(f"Gemini API rate limit exceeded: {exc}")

        # Connectivity / timeout
        if (
            "timeout" in low
            or "timed out" in low
            or "connection" in low
            or "network" in low
            or "deadline" in low
            or "unavailable" in low
        ):
            return GeminiNetworkError(f"Gemini API network error: {exc}")

        return GeminiServiceError(f"Unexpected Gemini API error: {exc}")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def generate_project_plan(
        self, title: str, description: str
    ) -> GeminiProjectPlanOutput:
        """Generate a structured fabrication plan for a student project.

        Raises:
            GeminiConfigurationError: API key missing.
            GeminiNetworkError: Connectivity or timeout failure.
            GeminiRateLimitError: Quota / 429 from Google.
            GeminiServiceError: Any other upstream error.
        """
        from google.genai import types  # type: ignore[import]

        client = self._get_client()

        prompt = (
            f"Project title: {title}\n\n"
            f"Project description:\n{description}\n\n"
            "Generate a complete fabrication plan following the system instructions. "
            "Return a structured JSON object matching the required schema exactly."
        )

        try:
            response = client.models.generate_content(
                model=self.MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=GeminiProjectPlanOutput,
                ),
            )
        except GeminiServiceError:
            raise
        except Exception as exc:
            raise self._wrap_sdk_error(exc) from exc

        try:
            return GeminiProjectPlanOutput.model_validate_json(response.text)
        except Exception as exc:
            raise GeminiServiceError(
                f"Failed to parse Gemini structured output: {exc}"
            ) from exc

    def generate_discovery_questions(self, idea: str) -> GeminiDiscoveryOutput:
        """Generate 3-5 targeted clarifying questions before full plan decomposition.

        Raises:
            GeminiConfigurationError: API key missing.
            GeminiNetworkError: Connectivity or timeout failure.
            GeminiRateLimitError: Quota / 429 from Google.
            GeminiServiceError: Any other upstream error.
        """
        from google.genai import types  # type: ignore[import]

        client = self._get_client()

        prompt = (
            f"Student hardware project idea:\n{idea}\n\n"
            "Ask 3 to 5 focused, beginner-friendly clarifying questions so the student "
            "can pin down what it should do, its constraints, budget, timing, and their "
            "tool experience before generating a full step-by-step build plan. "
            "Return structured JSON matching the schema."
        )

        try:
            response = client.models.generate_content(
                model=self.MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=_DISCOVERY_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=GeminiDiscoveryOutput,
                ),
            )
        except GeminiServiceError:
            raise
        except Exception as exc:
            raise self._wrap_sdk_error(exc) from exc

        try:
            return GeminiDiscoveryOutput.model_validate_json(response.text)
        except Exception as exc:
            raise GeminiServiceError(
                f"Failed to parse Gemini discovery output: {exc}"
            ) from exc

    def project_chat(
        self,
        title: str,
        description: str,
        steps: list,
        history: list[dict],
        user_message: str,
        active_step=None,
        subsystem_focus: Optional[str] = None,
    ) -> str:
        """Answer a follow-up question about a student's fabrication project.

        Args:
            title: Project title.
            description: Project description.
            steps: List of ProjectStep domain objects (used for context).
            history: Prior conversation turns as list of {"role": ..., "content": ...}
                     dicts (OpenAI-compatible format).
            user_message: The student's latest question.
            active_step: Optional ProjectStep currently open in Step-by-Step Build Mode.
            subsystem_focus: Optional subsystem focus lens for forked chat branches.

        Returns:
            Plain-text reply from Gemini.

        Raises:
            GeminiConfigurationError / GeminiNetworkError / GeminiRateLimitError /
            GeminiServiceError: same contract as generate_project_plan.
        """
        from google.genai import types  # type: ignore[import]

        client = self._get_client()

        # Build a concise project context preamble
        steps_text = ""
        if steps:
            lines = []
            for s in steps:
                signoff = " [STEWARD SIGN-OFF REQUIRED]" if s.requires_steward_signoff else ""
                lines.append(
                    f"  Step {s.step_order}: {s.title} ({s.subsystem}){signoff}\n"
                    f"    {s.instructions[:200]}"
                )
            steps_text = "\n".join(lines)

        active_step_block = ""
        if active_step is not None:
            facility_label = (
                active_step.facility.value
                if getattr(active_step, "facility", None) is not None
                and hasattr(active_step.facility, "value")
                else (getattr(active_step, "facility", None) or "general")
            )
            subsystem_label = (
                active_step.subsystem.value
                if hasattr(active_step.subsystem, "value")
                else str(active_step.subsystem)
            )
            safety_note = getattr(active_step, "safety_notes", None) or "Follow standard shop PPE rules."
            active_step_block = (
                "\n## Active Build Step Focus\n"
                f"The student is currently working on Step {active_step.step_order}: {active_step.title}\n"
                f"- Subsystem: {subsystem_label}\n"
                f"- Facility: {facility_label}\n"
                f"- Instructions: {active_step.instructions}\n"
                f"- Safety notes: {safety_note}\n"
                "Prioritize helping the student complete or troubleshoot this active step cleanly.\n"
            )

        focus_block = ""
        if subsystem_focus:
            focus_name = (
                subsystem_focus.value
                if hasattr(subsystem_focus, "value")
                else str(subsystem_focus)
            ).strip()
            if focus_name:
                focus_block = (
                    "\n## Subsystem Focus Lens\n"
                    f"The student forked this conversation branch specifically to explore the "
                    f"{focus_name.upper()} subsystem.\n"
                    f"Prioritize {focus_name} engineering tradeoffs, tooling, components, "
                    "tolerances, and diagnostics while calling out handoff interfaces with other subsystems.\n"
                )

        system_with_context = (
            f"{_SYSTEM_PROMPT}\n\n"
            f"## Current Project Context\n"
            f"Title: {title}\n"
            f"Description: {description}\n"
            f"Steps:\n{steps_text or '(no steps generated yet)'}\n"
            f"{active_step_block}"
            f"{focus_block}"
        )

        # Convert history dicts → google-genai Content objects
        contents: list = []
        for turn in history:
            role = turn.get("role", "user")
            content_text = turn.get("content", "")
            if role in ("user", "model"):
                contents.append(
                    types.Content(
                        role=role,
                        parts=[types.Part(text=content_text)],
                    )
                )

        contents.append(
            types.Content(
                role="user",
                parts=[types.Part(text=user_message)],
            )
        )

        try:
            response = client.models.generate_content(
                model=self.MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_with_context,
                ),
            )
        except GeminiServiceError:
            raise
        except Exception as exc:
            raise self._wrap_sdk_error(exc) from exc

        return response.text
