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
  if (JSON.parse(req.body).env.LIBRARY_ALWAYS_ON_CAP !== '0') throw Error('Library limit lost');
  result = JSON.parse(req.body).agent_config;
  return {json:async()=>({ok:true})};
};
"""
        exercise = """
applyConfig({env:{LIBRARY_ALWAYS_ON_CAP:'0'}, worlds:[{code:'hol',label:'Heart of the Lake'}, {code:'garden',label:'<Garden>'}],
  agent_config:{default_agent_id:'iris',agents:{
    iris:{initiative:{hol:true,independent:true,world_visits:{park:{enabled:true}}},
          platform_awareness:{park:'Keep me',garden:'Explore'}},
    bea:{platform_awareness:{garden:'Read a book'}}
  }}});
const assert = require('node:assert/strict');
assert.equal(TOTAL,6);
assert(buildStep2().includes('id="f-library-cap"'));
assert(buildStep2().indexOf('Supporting Agents') > buildStep2().indexOf('Max Tokens'));
for (let i=0; i<12; i++) modelHistory('ollama','local-'+i);
modelHistory('ollama','local-4');
assert.equal(modelHistory('ollama').length,10);
assert.equal(defaultModelFor('ollama'),'local-4');
assert(!modelHistory('openai').includes('local-4'));
const platforms = buildStep4();
assert(platforms.includes('&lt;Garden&gt;'));
for (const input of controls) assert(platforms.includes('data-initiative="'+input.dataset.initiative+'"'));
const center = platforms.split('id="community-panel"')[1].split('&lt;Garden&gt;')[0];
for (const title of ['Private journal','Voice (optional)','Companion initiative','Companion continuity','Visit limits for all worlds']) {
  assert(center.includes('<summary class="card-title">'+title+'</summary>'));
}
const lake = platforms.split('id="lake-panel"')[1].split('</details>')[0];
assert(lake.includes('data-initiative="hol"') && !lake.includes('<details'));
for (const id of ['discord-body','sl-body']) assert(platforms.includes('aria-controls="'+id+'"'));
assert(platforms.includes('id="f-world-garden"'));
assert(!buildStep6().includes('<textarea'));
assert.deepStrictEqual(STEP_NAMES.slice(2,4), ['Companion Identity', 'Platforms']);
assert(buildStep4().includes('f-sl-on'));
assert.match(buildStep6(), /3 · Companion Identity.*4 · Platforms.*4 · Initiative defaults/s);
assert(buildStep3().includes('f-extra') && !platforms.includes('f-extra'));
for (const key of ['command','hol','discord','sl','opensim']) {
  assert(platforms.includes('id="f-pa-'+key+'"'));
  fields['f-pa-'+key] = {value:'Guide '+key};
}
assert.equal(platforms.split('These instructions don’t grant access or enable tools.').length-1,6);
fields['f-extra'] = {value:'Custom context'};
const custom = 'Intro\\n\\n## Voice\\n\\nQuiet\\n\\n## Custom section\\nPoetry';
ac().persona_md = custom;
assert.equal(personaText(), custom);
fields['persona-1'] = {value:'Warm'};
fields['f-growth'] = {value:'review'};
fields['f-self-md'] = {value:'I write verse.'};
collectStep3();
assert.equal(ac().persona_md, custom.replace('Quiet', 'Warm'));
ac().markdown = true;
fields['persona-source'] = {value:custom};
fields['f-growth'] = {value:'direct'};
collectStep3();
assert.equal(ac().growth,'direct');
assert(buildStep3().includes('value="direct" selected'));
fields['f-growth'] = {value:'review'};
collectStep3();
fields['tool-memory'] = {checked:false};
collectStep5();
assert.match(buildStep6(), /Memory editing<.dt><dd>Off/);
collectStep4();
assert(platforms.includes('>Explore</textarea>'));
save().then(()=>{
  const {iris,bea}=result.agents;
  for (const input of controls) {
    assert.equal(iris.initiative[input.dataset.initiative],input.value);
    assert.equal(bea.initiative[input.dataset.initiative],undefined);
  }
  assert.deepEqual(iris.initiative.world_visits.garden,{enabled:true,independent:false});
  assert(iris.initiative.world_visits.park.enabled && iris.initiative.independent);
  assert.equal(iris.additional_context,'Custom context');
  assert.equal(iris.identity.persona_md, custom);
  assert.equal(iris.identity.self_md, 'I write verse.');
  assert.equal(iris.tools.growth, true);
  assert.equal(bea.tools.growth, false);
  assert.equal(iris.tools.memory,false);
  assert.equal(iris.tools.library,true);
  for (const key of ['command','hol','discord','sl','opensim']) {
    assert.equal(iris.platform_awareness[key], 'Guide '+key);
  }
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
        agent = persona.get_default_identity()["persona.md"]
        self.assertEqual(wizard["persona_md"], agent)
        self.assertIn(persona._MEMORY_GUIDANCE, persona._FRAMEWORK)
        self.assertNotIn(persona._MEMORY_GUIDANCE, agent)
        self.assertEqual([line[3:] for line in agent.splitlines() if line.startswith("## ")], [
            "Identity", "Personality and voice", "Values and relationships",
            "Interests and initiative", "Reflection and growth",
            "Boundaries", "Roleplay",
        ])
        for platform, phrase in {
            "command": "Keep private memories out of group replies",
            "discord": "only in DMs",
            "sl": "only in private IMs",
            "opensim": "only in private IMs",
        }.items():
            for prompts in (wizard["platform_awareness"], persona._DEFAULT_PLATFORM_AWARENESS):
                self.assertIn(phrase, prompts[platform])
                self.assertNotIn("after 40 turns", prompts[platform])
