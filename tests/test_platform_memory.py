import json
import shutil
import subprocess
import unittest
from pathlib import Path

from core import persona


class PlatformMemoryTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for wizard round trip")
    def test_registered_world_settings_round_trip(self):
        source = (Path(__file__).parents[1] / "setup/wizard.js").read_text(encoding="utf-8")
        harness = """
const history = new Map();
const localStorage = {getItem:key=>history.get(key), setItem:(key,value)=>history.set(key,value)};
const fields = {'btn-next':{}, 'page-title':{}, 'save-result':{},
  'world-enable-garden':{checked:true}, 'world-auto-garden':{checked:false},
  'f-world-garden':{value:'Enjoy the roses'}};
const controls = ['daily','quiet','greetings','repeats','idle'].map((name,index)=>({
  type:'number',dataset:{initiative:'command_'+name},value:String(index)
}));
const document = {addEventListener(){}, getElementById:id=>fields[id],
  querySelectorAll:selector=>selector==='[data-initiative]' ? controls : []};
let result;
const fetch = async (url, req) => {
  result = JSON.parse(req.body).agent_config;
  return {json:async()=>({ok:true})};
};
"""
        exercise = """
applyConfig({worlds:[{code:'hol',label:'Heart of the Lake'}, {code:'garden',label:'<Garden>'}],
  agent_config:{default_agent_id:'iris',agents:{
    iris:{initiative:{hol:true,independent:true,world_visits:{park:{enabled:true}}},
          platform_awareness:{park:'Keep me',garden:'Explore'}},
    bea:{platform_awareness:{garden:'Read a book'}}
  }}});
const assert = require('node:assert/strict');
assert.equal(TOTAL,7);
assert(buildStep2().indexOf('Supporting Agents') > buildStep2().indexOf('Max Tokens'));
for (let i=0; i<12; i++) modelHistory('ollama','local-'+i);
modelHistory('ollama','local-4');
assert.equal(modelHistory('ollama').length,10);
assert.equal(defaultModelFor('ollama'),'local-4');
assert(!modelHistory('openai').includes('local-4'));
assert(initiativeCards().includes('&lt;Garden&gt;'));
for (const input of controls) assert(initiativeCards().includes('data-initiative="'+input.dataset.initiative+'"'));
assert(!buildStep6().includes('f-world-garden'));
assert(buildStep4().includes('f-extra') && !buildStep6().includes('f-extra'));
assert.match(buildStep6(), /f-pa-command.*f-pa-discord.*f-pa-hol.*f-pa-sl.*f-pa-opensim/s);
fields['f-extra'] = {value:'Custom context'};
collectStep4();
fields['tool-memory'] = {checked:false};
collectStep5();
assert.match(buildStep7(), /Memory editing<.dt><dd>Off/);
collectStep3();
assert(buildStep6().includes('>Explore</textarea>'));
collectStep6();
save().then(()=>{
  const {iris,bea}=result.agents;
  for (const input of controls) {
    assert.equal(iris.initiative[input.dataset.initiative],input.value);
    assert.equal(bea.initiative[input.dataset.initiative],undefined);
  }
  assert.deepEqual(iris.initiative.world_visits.garden,{enabled:true,independent:false});
  assert(iris.initiative.world_visits.park.enabled && iris.initiative.independent);
  assert.equal(iris.additional_context,'Custom context');
  assert.equal(iris.tools.memory,false);
  assert.equal(iris.tools.library,true);
  assert.equal(iris.platform_awareness.garden,'Enjoy the roses');
  assert.equal(iris.platform_awareness.park,'Keep me');
  assert.equal(bea.platform_awareness.garden,'Read a book');
});
"""
        subprocess.run(["node"], input=harness + source + exercise, text=True, check=True)

    def test_grid_selects_guidance_without_changing_tool_scope(self):
        ctx = persona.MessageContext("sl", "u", "chat", "Name", sl_grid="opensim")
        self.assertEqual(ctx.awareness_platform, "opensim")
        self.assertEqual(ctx.platform, "sl")
        ctx.sl_grid = "discord"
        self.assertEqual(ctx.awareness_platform, "sl")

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
