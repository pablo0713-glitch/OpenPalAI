import json
import shutil
import subprocess
import unittest
from pathlib import Path

from core import persona


class PlatformMemoryTests(unittest.TestCase):
    def test_custom_platform_instructions_survive_loading(self):
        custom = {"command": "Use my group rules.", "sl": "Keep IMs brief."}
        agent = persona._normalize_companion("example", {"platform_awareness": custom})
        for platform, text in custom.items():
            self.assertEqual(persona._get_platform_awareness(agent, platform), text)

    @unittest.skipUnless(shutil.which("node"), "Node required for wizard defaults")
    def test_wizard_and_runtime_memory_guidance(self):
        source = (Path(__file__).parents[1] / "setup/wizard.js").read_text(encoding="utf-8")
        defaults = source.split("\n};", 1)[0] + "\n};\nconsole.log(JSON.stringify(D))"
        wizard = json.loads(subprocess.check_output(["node", "-e", defaults]))
        self.assertTrue(wizard["agent_md"].endswith(persona._MEMORY_GUIDANCE))
        self.assertTrue(persona.get_default_identity()["agent.md"].endswith(persona._MEMORY_GUIDANCE))
        for platform, phrase in {
            "command": "Keep private memories out of group replies",
            "discord": "only in DMs",
            "sl": "only in private IMs",
            "opensim": "only in private IMs",
        }.items():
            for prompts in (wizard["platform_awareness"], persona._DEFAULT_PLATFORM_AWARENESS):
                self.assertIn(phrase, prompts[platform])
                self.assertNotIn("after 40 turns", prompts[platform])
