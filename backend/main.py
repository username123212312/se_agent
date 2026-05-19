from __future__ import annotations

import ast
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import re
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from huggingface_hub import InferenceClient, list_models
from pydantic import BaseModel
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


FP_WEIGHTS = {
    "EI": {"low": 3, "avg": 4, "high": 6},
    "EO": {"low": 4, "avg": 5, "high": 7},
    "EQ": {"low": 3, "avg": 4, "high": 6},
    "ILF": {"low": 7, "avg": 10, "high": 15},
    "EIF": {"low": 5, "avg": 7, "high": 10},
}

UCP_ACTOR_WEIGHTS = {"simple": 1, "average": 2, "complex": 3}
UCP_USECASE_WEIGHTS = {"simple": 5, "average": 10, "complex": 15}

TECH_FACTOR_WEIGHTS = [2, 1, 1, 1, 1, 0.5, 0.5, 2, 1, 1, 1, 1, 1]
ENV_FACTOR_WEIGHTS = [1.5, 0.5, 1, 0.5, 1, 2, -1, -1]

INTERVIEW_STEPS = [
    {
        "key": "project_name",
        "type": "text",
        "question": "What is the project name?",
    },
    {
        "key": "project_description",
        "type": "text",
        "question": "Give me a short description of the system.",
    },
    {
        "key": "hourly_rate",
        "type": "number",
        "question": "What hourly rate should I use for cost estimation?",
    },
    {
        "key": "fp_ei",
        "type": "triple",
        "question": "For Function Point analysis, how many External Inputs (EI) are there in low, average, and high complexity?",
    },
    {
        "key": "fp_eo",
        "type": "triple",
        "question": "How many External Outputs (EO) are there in low, average, and high complexity?",
    },
    {
        "key": "fp_eq",
        "type": "triple",
        "question": "How many External Queries (EQ) are there in low, average, and high complexity?",
    },
    {
        "key": "fp_ilf",
        "type": "triple",
        "question": "How many Internal Logical Files (ILF) are there in low, average, and high complexity?",
    },
    {
        "key": "fp_eif",
        "type": "triple",
        "question": "How many External Interface Files (EIF) are there in low, average, and high complexity?",
    },
    {
        "key": "gsc",
        "type": "list",
        "count": 14,
        "min": 0,
        "max": 5,
        "question": "Rate these 14 General System Characteristics from 0 to 5 in this order: data communications, distributed processing, performance, heavily used configuration, transaction rate, online data entry, end-user efficiency, online update, complex processing, reusability, installation ease, operational ease, multiple sites, facilitate change.",
    },
    {
        "key": "actors",
        "type": "triple_named",
        "question": "How many actors are there? Give the counts for simple, average, and complex actors.",
    },
    {
        "key": "use_cases",
        "type": "triple_named",
        "question": "How many use cases are there? Give the counts for simple, average, and complex use cases.",
    },
    {
        "key": "technical_factors",
        "type": "list",
        "count": 13,
        "min": 0,
        "max": 5,
        "question": "Rate these 13 technical factors from 0 to 5 in order: distributed system, performance objectives, end-user efficiency, complex internal processing, reusable code, easy to install, easy to use, portability, easy to change, concurrency, special security, third-party access, training needs.",
    },
    {
        "key": "environmental_factors",
        "type": "list",
        "count": 8,
        "min": 0,
        "max": 5,
        "question": "Rate these 8 environmental factors from 0 to 5 in order: familiarity with development process, application experience, OO experience, lead analyst capability, motivation, stable requirements, part-time staff, difficult programming language.",
    },
    {
        "key": "fp_productivity",
        "type": "number",
        "question": "What FP productivity should I use, in hours per FP?",
    },
    {
        "key": "ucp_productivity",
        "type": "number",
        "question": "What UCP productivity should I use, in hours per UCP?",
    },
]

INTERVIEW_INDEX = {step["key"]: index for index, step in enumerate(INTERVIEW_STEPS)}


@dataclass
class InterviewState:
    session_id: str
    step_index: int = 0
    answers: Dict[str, Any] = field(default_factory=dict)


STATE_LOCK = Lock()
INTERVIEW_SESSIONS: Dict[str, InterviewState] = {}


@dataclass
class ProjectInfo:
    name: str
    description: str
    hourly_rate: float
    fp_productivity: float
    ucp_productivity: float


@dataclass
class FPInput:
    ei: Dict[str, int]
    eo: Dict[str, int]
    eq: Dict[str, int]
    ilf: Dict[str, int]
    eif: Dict[str, int]
    gsc: List[int]


@dataclass
class UCPInput:
    actors: Dict[str, int]
    use_cases: Dict[str, int]
    technical_factors: List[int]
    environmental_factors: List[int]


def complexity_level(score: float) -> str:
    if score < 100:
        return "Low"
    if score < 300:
        return "Medium"
    return "High"


def calculate_fp(fp_in: FPInput) -> Dict[str, float]:
    ufp = 0
    for key, values in [
        ("EI", fp_in.ei),
        ("EO", fp_in.eo),
        ("EQ", fp_in.eq),
        ("ILF", fp_in.ilf),
        ("EIF", fp_in.eif),
    ]:
        ufp += values["low"] * FP_WEIGHTS[key]["low"]
        ufp += values["avg"] * FP_WEIGHTS[key]["avg"]
        ufp += values["high"] * FP_WEIGHTS[key]["high"]

    tdi = sum(fp_in.gsc)
    vaf = 0.65 + (0.01 * tdi)
    fp = ufp * vaf
    return {"UFP": ufp, "TDI": tdi, "VAF": vaf, "FP": fp}


def calculate_ucp(ucp_in: UCPInput) -> Dict[str, float]:
    uaw = sum(ucp_in.actors[k] * UCP_ACTOR_WEIGHTS[k] for k in UCP_ACTOR_WEIGHTS)
    uucw = sum(ucp_in.use_cases[k] * UCP_USECASE_WEIGHTS[k] for k in UCP_USECASE_WEIGHTS)

    t_factor = sum(score * weight for score, weight in zip(ucp_in.technical_factors, TECH_FACTOR_WEIGHTS))
    e_factor = sum(score * weight for score, weight in zip(ucp_in.environmental_factors, ENV_FACTOR_WEIGHTS))

    tcf = 0.6 + (0.01 * t_factor)
    ecf = 1.4 + (-0.03 * e_factor)

    uucp = uaw + uucw
    ucp = uucp * tcf * ecf

    return {
        "UAW": uaw,
        "UUCW": uucw,
        "UUCP": uucp,
        "TCF": tcf,
        "ECF": ecf,
        "UCP": ucp,
    }


def combine_estimates(project: ProjectInfo, fp_result: Dict[str, float], ucp_result: Dict[str, float]) -> Dict[str, float | str]:
    fp_hours = fp_result["FP"] * project.fp_productivity
    ucp_hours = ucp_result["UCP"] * project.ucp_productivity

    blended_hours = (fp_hours + ucp_hours) / 2.0
    blended_size = (fp_result["FP"] + ucp_result["UCP"]) / 2.0
    estimated_cost = blended_hours * project.hourly_rate

    return {
        "fp_hours": fp_hours,
        "ucp_hours": ucp_hours,
        "blended_hours": blended_hours,
        "blended_size": blended_size,
        "estimated_cost": estimated_cost,
        "complexity": complexity_level(blended_size),
    }


def generate_pdf_report(
    output_path: Path,
    project: ProjectInfo,
    fp_input: FPInput,
    ucp_input: UCPInput,
    fp_result: Dict[str, float],
    ucp_result: Dict[str, float],
    final_result: Dict[str, float | str],
) -> None:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(output_path), pagesize=A4)
    story = []

    def add_line(text: str) -> None:
        story.append(Paragraph(text, styles["Normal"]))
        story.append(Spacer(1, 6))

    story.append(Paragraph("Software Estimation Report", styles["Title"]))
    story.append(Spacer(1, 12))

    add_line(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    add_line(f"Project Name: {project.name}")
    add_line(f"Description: {project.description}")
    add_line(f"Hourly Rate: ${project.hourly_rate:.2f}")
    story.append(Spacer(1, 10))

    story.append(Paragraph("Collected Inputs", styles["Heading2"]))
    story.append(Spacer(1, 8))

    add_line("Function Point Inputs")
    add_line(f"EI: {fp_input.ei}")
    add_line(f"EO: {fp_input.eo}")
    add_line(f"EQ: {fp_input.eq}")
    add_line(f"ILF: {fp_input.ilf}")
    add_line(f"EIF: {fp_input.eif}")
    add_line(f"GSC (0-5): {fp_input.gsc}")
    story.append(Spacer(1, 6))

    add_line("Use Case Point Inputs")
    add_line(f"Actors: {ucp_input.actors}")
    add_line(f"Use Cases: {ucp_input.use_cases}")
    add_line(f"Technical Factors (0-5): {ucp_input.technical_factors}")
    add_line(f"Environmental Factors (0-5): {ucp_input.environmental_factors}")
    story.append(Spacer(1, 10))

    story.append(Paragraph("Calculation Results", styles["Heading2"]))
    story.append(Spacer(1, 8))

    add_line(f"FP Result: {fp_result}")
    add_line(f"UCP Result: {ucp_result}")
    add_line(f"Final Estimate: {final_result}")

    story.append(Spacer(1, 12))
    story.append(Paragraph("Summary", styles["Heading2"]))
    story.append(Spacer(1, 8))
    add_line(
        "This estimate combines FP and UCP methods to provide a balanced projection "
        f"for project size, effort, and cost. Final blended effort is {final_result['blended_hours']:.2f} hours "
        f"with estimated cost ${final_result['estimated_cost']:.2f}."
    )

    doc.build(story)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QuickAnalyzeRequest(BaseModel):
    description: str
    model: Optional[str] = None
    token: Optional[str] = None


class ProjectInfoRequest(BaseModel):
    name: str
    description: Optional[str] = ""
    hourly_rate: float = 50.0
    fp_productivity: float = 8.0
    ucp_productivity: float = 20.0


class FPInputRequest(BaseModel):
    ei: Dict[str, int]
    eo: Dict[str, int]
    eq: Dict[str, int]
    ilf: Dict[str, int]
    eif: Dict[str, int]
    gsc: List[int]


class UCPInputRequest(BaseModel):
    actors: Dict[str, int]
    use_cases: Dict[str, int]
    technical_factors: List[int]
    environmental_factors: List[int]


class EstimateRequest(BaseModel):
    project: ProjectInfoRequest
    fp_input: FPInputRequest
    ucp_input: UCPInputRequest


class ChatRequest(BaseModel):
    message: str
    model: Optional[str] = None
    token: Optional[str] = None
    session_id: Optional[str] = None


def to_dataclass_project(project: ProjectInfoRequest) -> ProjectInfo:
    return ProjectInfo(
        name=project.name,
        description=project.description or "",
        hourly_rate=project.hourly_rate,
        fp_productivity=project.fp_productivity,
        ucp_productivity=project.ucp_productivity,
    )


def to_dataclass_fp(fp_input: FPInputRequest) -> FPInput:
    return FPInput(
        ei=fp_input.ei,
        eo=fp_input.eo,
        eq=fp_input.eq,
        ilf=fp_input.ilf,
        eif=fp_input.eif,
        gsc=fp_input.gsc,
    )


def to_dataclass_ucp(ucp_input: UCPInputRequest) -> UCPInput:
    return UCPInput(
        actors=ucp_input.actors,
        use_cases=ucp_input.use_cases,
        technical_factors=ucp_input.technical_factors,
        environmental_factors=ucp_input.environmental_factors,
    )


def normalize_text(value: str) -> str:
    return value.strip()


def parse_number(value: str, *, minimum: float | None = None, maximum: float | None = None) -> float:
    raw = normalize_text(value)
    match = re.search(r"-?\d+(?:\.\d+)?", raw)
    if not match:
        raise ValueError("Please provide a number.")
    parsed = float(match.group(0))
    if minimum is not None and parsed < minimum:
        raise ValueError(f"Please enter a value greater than or equal to {minimum}.")
    if maximum is not None and parsed > maximum:
        raise ValueError(f"Please enter a value less than or equal to {maximum}.")
    return parsed


def parse_number_list(value: str, expected_count: int, *, minimum: int | None = None, maximum: int | None = None) -> List[int]:
    numbers = [int(match) for match in re.findall(r"-?\d+", value)]
    if len(numbers) < expected_count:
        raise ValueError(f"Please provide {expected_count} numbers separated by commas or spaces.")
    numbers = numbers[:expected_count]
    for number in numbers:
        if minimum is not None and number < minimum:
            raise ValueError(f"Each value must be at least {minimum}.")
        if maximum is not None and number > maximum:
            raise ValueError(f"Each value must be at most {maximum}.")
    return numbers


def parse_triple(value: str) -> Dict[str, int]:
    low, average, high = parse_number_list(value, 3, minimum=0)
    return {"low": low, "avg": average, "high": high}


def parse_triple_named(value: str) -> Dict[str, int]:
    simple, average, complex_count = parse_number_list(value, 3, minimum=0)
    return {"simple": simple, "average": average, "complex": complex_count}


def get_or_create_session(session_id: Optional[str]) -> InterviewState:
    with STATE_LOCK:
        if session_id and session_id in INTERVIEW_SESSIONS:
            return INTERVIEW_SESSIONS[session_id]

        new_session_id = session_id or str(uuid4())
        state = InterviewState(session_id=new_session_id)
        INTERVIEW_SESSIONS[new_session_id] = state
        return state


def current_question(state: InterviewState) -> str:
    if state.step_index >= len(INTERVIEW_STEPS):
        return "I have collected everything I need."
    return INTERVIEW_STEPS[state.step_index]["question"]


def store_answer(state: InterviewState, step: dict[str, Any], message: str) -> str:
    key = step["key"]
    step_type = step["type"]

    if step_type == "text":
        answer = normalize_text(message)
        if not answer:
            raise ValueError("Please enter a value.")
        state.answers[key] = answer
        return answer

    if step_type == "number":
        number = parse_number(message, minimum=0)
        state.answers[key] = number
        if key == "hourly_rate":
            return f"${number:.2f}"
        return str(number)

    if step_type == "triple":
        parsed = parse_triple(message)
        state.answers[key] = parsed
        return f"low {parsed['low']}, average {parsed['avg']}, high {parsed['high']}"

    if step_type == "triple_named":
        parsed = parse_triple_named(message)
        state.answers[key] = parsed
        return f"simple {parsed['simple']}, average {parsed['average']}, complex {parsed['complex']}"

    if step_type == "list":
        count = int(step["count"])
        minimum = step.get("min")
        maximum = step.get("max")
        parsed = parse_number_list(message, count, minimum=minimum, maximum=maximum)
        state.answers[key] = parsed
        return ", ".join(str(item) for item in parsed)

    raise ValueError("Unsupported interview step.")


def build_project_from_state(state: InterviewState) -> ProjectInfo:
    return ProjectInfo(
        name=str(state.answers.get("project_name") or "Unnamed Project"),
        description=str(state.answers.get("project_description") or "No description provided"),
        hourly_rate=float(state.answers.get("hourly_rate") or 50.0),
        fp_productivity=float(state.answers.get("fp_productivity") or 8.0),
        ucp_productivity=float(state.answers.get("ucp_productivity") or 20.0),
    )


def build_fp_from_state(state: InterviewState) -> FPInput:
    return FPInput(
        ei=state.answers.get("fp_ei", {"low": 0, "avg": 0, "high": 0}),
        eo=state.answers.get("fp_eo", {"low": 0, "avg": 0, "high": 0}),
        eq=state.answers.get("fp_eq", {"low": 0, "avg": 0, "high": 0}),
        ilf=state.answers.get("fp_ilf", {"low": 0, "avg": 0, "high": 0}),
        eif=state.answers.get("fp_eif", {"low": 0, "avg": 0, "high": 0}),
        gsc=state.answers.get("gsc", [0] * 14),
    )


def build_ucp_from_state(state: InterviewState) -> UCPInput:
    return UCPInput(
        actors=state.answers.get("actors", {"simple": 0, "average": 0, "complex": 0}),
        use_cases=state.answers.get("use_cases", {"simple": 0, "average": 0, "complex": 0}),
        technical_factors=state.answers.get("technical_factors", [0] * 13),
        environmental_factors=state.answers.get("environmental_factors", [0] * 8),
    )


def build_completion_message(state: InterviewState) -> tuple[str, Dict[str, Any]]:
    project = build_project_from_state(state)
    fp_input = build_fp_from_state(state)
    ucp_input = build_ucp_from_state(state)

    fp_result = calculate_fp(fp_input)
    ucp_result = calculate_ucp(ucp_input)
    final_result = combine_estimates(project, fp_result, ucp_result)

    summary = (
        f"Estimation complete for {project.name}. "
        f"FP: {fp_result['FP']:.2f}, UCP: {ucp_result['UCP']:.2f}, "
        f"blended effort: {final_result['blended_hours']:.2f} hours, "
        f"estimated cost: ${final_result['estimated_cost']:.2f}."
    )

    payload = {
        "project": {
            "name": project.name,
            "description": project.description,
            "hourly_rate": project.hourly_rate,
            "fp_productivity": project.fp_productivity,
            "ucp_productivity": project.ucp_productivity,
        },
        "fp": fp_result,
        "ucp": ucp_result,
        "final": final_result,
    }

    return summary, payload


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/models")
def models(token: Optional[str] = None):
    if not token:
        raise HTTPException(status_code=400, detail="Missing HF token")
    try:
        models = list_models(filter="text-generation", limit=50, use_auth_token=token)
        ids = [m.modelId for m in models if "text-generation" in (m.pipeline_tag or "")][:40]
        return {"models": ids}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def call_hf_generation(message: str, model: Optional[str], token: Optional[str]) -> str:
    if not token:
        raise ValueError("Missing HF token")
    client = InferenceClient(api_key=token)

    def extract_hf_text(raw: Any) -> str:
        def as_dict(obj: Any) -> Any:
            if obj is None:
                return None
            if isinstance(obj, dict):
                return obj
            dump = getattr(obj, "model_dump", None)
            if callable(dump):
                try:
                    return dump()
                except Exception:
                    pass
            return None

        if isinstance(raw, list) and raw:
            return extract_hf_text(raw[0])

        if isinstance(raw, dict):
            choices = raw.get("choices") or []
            if choices:
                message_obj = choices[0].get("message") or {}
                return message_obj.get("content") or message_obj.get("reasoning_content") or choices[0].get("text") or str(raw)
            return raw.get("generated_text") or raw.get("text") or str(raw)

        raw_dict = as_dict(raw)
        if raw_dict:
            choices = raw_dict.get("choices") or []
            if choices:
                choice_dict = as_dict(choices[0]) or choices[0]
                message_dict = as_dict(choice_dict.get("message")) or choice_dict.get("message") or {}
                if isinstance(message_dict, dict):
                    content = message_dict.get("content")
                    if content:
                        return content
                    reasoning_content = message_dict.get("reasoning_content")
                    if reasoning_content:
                        return reasoning_content
                text = choice_dict.get("text")
                if text:
                    return text
            generated_text = raw_dict.get("generated_text")
            if generated_text:
                return generated_text
            text = raw_dict.get("text")
            if text:
                return text

        choices = getattr(raw, "choices", None)
        if choices:
            first_choice = choices[0]
            message_obj = getattr(first_choice, "message", None)
            if message_obj is not None:
                content = getattr(message_obj, "content", None)
                if content:
                    return content
                reasoning_content = getattr(message_obj, "reasoning_content", None)
                if reasoning_content:
                    return reasoning_content
            text = getattr(first_choice, "text", None)
            if text:
                return text

        generated_text = getattr(raw, "generated_text", None)
        if generated_text:
            return generated_text

        text = getattr(raw, "text", None)
        if text:
            return text

        raw_text = str(raw)
        match = re.search(r"reasoning_content=(['\"])((?:[^\\]|\\.)*?)\1", raw_text, re.S)
        if match:
            try:
                return ast.literal_eval(match.group(1) + match.group(2) + match.group(1))
            except Exception:
                return match.group(2)

        return raw_text

    try:
        raw = client.text_generation(message, model=model, max_new_tokens=300, temperature=0.2)
        return extract_hf_text(raw)
    except Exception:
        raw = client.chat_completion(
            model=model,
            messages=[{"role": "user", "content": message}],
            max_tokens=300,
            temperature=0.2,
        )
        return extract_hf_text(raw)


@app.post("/api/chat")
def chat(req: ChatRequest):
    try:
        # Require an HF token to start the guided interview
        if not req.token:
            raise HTTPException(status_code=400, detail="Missing Hugging Face token. Please provide your API token to start the interview.")

        state = get_or_create_session(req.session_id)
        message = normalize_text(req.message)

        if not message:
            if state.step_index == 0 and not state.answers:
                return {
                    "session_id": state.session_id,
                    "done": False,
                    "reply": "I will guide you through the estimation questions.",
                    "question": current_question(state),
                }

            return {
                "session_id": state.session_id,
                "done": False,
                "reply": current_question(state),
            }

        if state.step_index >= len(INTERVIEW_STEPS):
            summary, payload = build_completion_message(state)
            return {
                "session_id": state.session_id,
                "done": True,
                "reply": summary,
                **payload,
            }

        step = INTERVIEW_STEPS[state.step_index]
        saved_value = store_answer(state, step, message)
        state.step_index += 1

        if state.step_index >= len(INTERVIEW_STEPS):
            summary, payload = build_completion_message(state)
            return {
                "session_id": state.session_id,
                "done": True,
                "reply": summary,
                **payload,
            }

        next_question = current_question(state)
        return {
            "session_id": state.session_id,
            "done": False,
            "reply": f"Saved {step['key']} as {saved_value}. Next: {next_question}",
            "question": next_question,
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/quick_analyze")
def quick_analyze(req: QuickAnalyzeRequest):
    prompt = f"Analyze and suggest EI/EO/ILF/EIF counts for: {req.description}"
    try:
        reply = call_hf_generation(prompt, req.model, req.token)
        return {"reply": reply}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/estimate")
def estimate(req: EstimateRequest):
    try:
        fp_in = to_dataclass_fp(req.fp_input)
        ucp_in = to_dataclass_ucp(req.ucp_input)
        project = to_dataclass_project(req.project)

        fp_res = calculate_fp(fp_in)
        ucp_res = calculate_ucp(ucp_in)
        final = combine_estimates(project, fp_res, ucp_res)

        return {
            "project": req.project.dict(),
            "fp": fp_res,
            "ucp": ucp_res,
            "final": final,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/report")
def report(req: EstimateRequest):
    try:
        fp_in = to_dataclass_fp(req.fp_input)
        ucp_in = to_dataclass_ucp(req.ucp_input)
        project = to_dataclass_project(req.project)

        fp_res = calculate_fp(fp_in)
        ucp_res = calculate_ucp(ucp_in)
        final = combine_estimates(project, fp_res, ucp_res)

        project_root = Path(__file__).resolve().parent.parent
        safe_project_name = re.sub(r"[^A-Za-z0-9_-]+", "_", project.name).strip("_") or "project"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"{safe_project_name}_estimation_{timestamp}.pdf"
        output_path = project_root / output_filename

        generate_pdf_report(output_path, project, fp_in, ucp_in, fp_res, ucp_res, final)

        return FileResponse(path=str(output_path), filename=output_filename, media_type='application/pdf')
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
