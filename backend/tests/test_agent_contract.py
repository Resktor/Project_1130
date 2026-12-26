"""Public surface checks. No server, student data or hardware configuration required."""

import json
import re
import unittest
from pathlib import Path

from app.agent import create_runtime
from app.agent.server import app as standalone
from app.main import app

# Parameter names can change without changing an HTTP path.
REQUIRED = {
    "agents": "POST GET/{} POST/{}/start POST/{}/pause POST/{}/resume POST/{}/stop GET/{}/state",
    "sessions": "POST GET/{} POST/{}/events POST/{}/restore GET/{}/history GET/{}/stream",
    "tools": "GET GET/{} POST/{}/execute",
    "executions": "GET/{} POST/{}/cancel",
    "students": "GET/{}/memory GET/{}/profile GET/{}/progress DELETE/{}/memory",
    "devices": "GET GET/{}/state GET/{}/capabilities POST/{}/connect POST/{}/disconnect",
    "health": "GET",
    "metrics": "GET",
    "traces": "GET/{}",
}
TOOLS = {
    "robot": "get_state get_battery get_posture speak stop_speaking listen stop_listening expression gesture motion light stop_motion get_capabilities",
    "perception": "observe get_presence get_activity detect_silence get_attention get_audio_level",
    "lesson": "start pause resume restart get_progress generate_task evaluate_answer provide_hint correct_expression adjust_difficulty extend_practice finish",
    "memory": "retrieve store update forget get_student_profile get_learning_history",
    "tablet": "show_content update_map highlight show_feedback show_question wait_for_input",
    "backend": "get_student get_course get_material save_progress submit_assessment generate_report",
}


def routes(paths):
    return {
        (method.upper(), re.sub(r"{[^}]+}", "{}", path))
        for path, operations in paths.items()
        for method in operations
        if method in {"get", "post", "put", "patch", "delete"}
    }


class Contracts(unittest.TestCase):
    def test_versioned_routes_and_stream_are_in_both_hosts(self):
        public = standalone.openapi()["paths"]
        versioned = {
            k: v for k, v in app.openapi()["paths"].items() if k.startswith("/api/v1/")
        }
        self.assertEqual(versioned, public)
        required = set()
        for prefix, endpoints in REQUIRED.items():
            for endpoint in endpoints.split():
                method, slash, suffix = endpoint.partition("/")
                required.add((method, "/api/v1/" + prefix + slash + suffix))
        self.assertEqual(required - routes(public), set())

    def test_documented_routes_and_chapter_memory_contracts(self):
        saved = json.loads(
            (Path(__file__).resolve().parents[2] / "docs/openapi.json").read_text(
                encoding="utf-8"
            )
        )
        paths = app.openapi()["paths"]
        self.assertEqual(routes(saved["paths"]), routes(paths))
        for endpoint in (
            "/api/classroom/memory/{unit}",
            "/api/v1/students/{student}/courses/{unit}/evidence",
        ):
            content = paths[endpoint]["get"]["responses"]["200"]["content"]
            self.assertEqual(
                content["application/json"]["schema"]["$ref"],
                "#/components/schemas/EvidencePage",
            )
        output = paths["/api/classroom/lessons/{sid}/microphone"]["post"]["responses"][
            "200"
        ]
        self.assertEqual(set(output["content"]), {"application/octet-stream"})

    def test_reserved_tools_have_explicit_availability_and_permissions(self):
        registry = create_runtime().engine.registry
        required = {
            prefix + "." + name
            for prefix, names in TOOLS.items()
            for name in names.split()
        }
        self.assertEqual(required - registry.keys(), set())
        for tool in registry.values():
            self.assertEqual(
                tool.handler is None,
                tool.mode in {"unsupported", "not_configured"},
                tool.name,
            )
            if tool.mode == "supervised":
                self.assertEqual(tool.permissions, ("classroom",))
