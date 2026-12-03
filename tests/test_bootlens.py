import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from bootlens.core import analyze
ROOT=Path(__file__).resolve().parent.parent
FIXED=(ROOT/'examples/robot-fixed.build').read_text()
BROKEN=(ROOT/'examples/robot-broken.build').read_text()
CONTRACT=json.loads((ROOT/'examples/robot-contract.json').read_text())

def codes(r): return {f['code'] for f in r['findings']}
class CoreTests(unittest.TestCase):
    def test_documented_repair(self):
        bad=analyze(BROKEN,CONTRACT); good=analyze(FIXED,CONTRACT)
        self.assertTrue({'Q202','Q203','Q206','Q301','Q303','Q304','Q305'}<=codes(bad))
        self.assertEqual(good['status'],'NO_FINDINGS')
        self.assertEqual((bad['wait_ceiling_seconds'],good['wait_ceiling_seconds']),(8,2))
    def test_missing_image_command(self):
        r=analyze(FIXED.rsplit('robot-panel',1)[0],CONTRACT)
        self.assertIn('Q202',codes(r))
    def test_wait_before_provider_cannot_satisfy_consumer(self):
        self.assertIn('Q304',codes(analyze(BROKEN,CONTRACT)))
    def test_external_waitfor_requires_packaged_binary(self):
        r=analyze(FIXED.replace('    waitfor','    [+external] waitfor'),CONTRACT)
        self.assertIn('Q202',codes(r)); self.assertIn('Q304',codes(r))
        self.assertEqual(r['wait_ceiling_seconds'],0)
    def test_persistent_modifiers(self):
        r=analyze(FIXED.replace('    waitfor','    [+external]\n    waitfor'),CONTRACT)
        self.assertIn('Q202',codes(r))
    def test_local_modifier_does_not_leak(self):
        r=analyze(FIXED.replace('    robot-state-service &','    [+external] robot-state-service &'),CONTRACT)
        self.assertEqual(r['status'],'NO_FINDINGS')
    def test_background_wait(self):
        r=analyze(FIXED.replace('2.0','2.0 &'),CONTRACT)
        self.assertTrue({'Q302','Q304'}<=codes(r))
    def test_zero_wait_no_sync(self):
        r=analyze(FIXED.replace('2.0','0.0'),CONTRACT)
        self.assertIn('Q304',codes(r))
    def test_default_wait_timeout(self):
        r=analyze(FIXED.replace(' 2.0',''),CONTRACT)
        self.assertEqual(r['wait_ceiling_seconds'],5)
    def test_reopen_wait(self):
        r=analyze(FIXED.replace('waitfor','reopen'),CONTRACT)
        self.assertEqual(r['status'],'NO_FINDINGS')
    def test_bad_wait_argument(self):
        for v in ('NaN','-1','1.33','inf','1 1'):
            with self.subTest(v=v):self.assertIn('B001',codes(analyze(FIXED.replace('2.0',v),CONTRACT)))
    def test_shell_pipe_is_not_supported(self):
        r=analyze(FIXED.replace('robot-panel &','robot-panel | other &'),CONTRACT)
        self.assertIn('Q201',codes(r))
    def test_quoted_pipe_is_text(self):
        r=analyze(FIXED.replace('Boot configuration end','a | b > c'),CONTRACT)
        self.assertNotIn('Q201',codes(r))
    def test_directory_is_not_executable(self):
        r=analyze(FIXED.replace('\nrobot-panel\n','\n[type=dir] robot-panel\n'),CONTRACT)
        self.assertIn('Q202',codes(r))
    def test_symlink_command_resolves(self):
        r=analyze(FIXED.replace('\nrobot-panel\n','\nactual-panel\n[type=link] robot-panel=actual-panel\n'),CONTRACT)
        self.assertEqual(r['status'],'NO_FINDINGS')
    def test_symlink_cycle(self):
        r=analyze(FIXED+'[type=link] a=b\n[type=link] b=a\n')
        self.assertIn('Q104',codes(r))
    def test_runtime_symlink_order(self):
        line='    procmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2\n'
        r=analyze(FIXED.replace(line,'').replace('    robot-panel &',line+'    robot-panel &'),CONTRACT)
        self.assertIn('Q206',codes(r))
    def test_exact_path_not_basename_match(self):
        r=analyze(FIXED.replace('\nrobot-panel\n','\n/elsewhere/robot-panel=robot-panel\n'),CONTRACT)
        self.assertIn('Q202',codes(r))
    def test_explicit_absolute_linker(self):
        line='    procmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2\n'
        r=analyze(FIXED.replace(line,'').replace('\nldqnx-64.so.2\n','\n/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\n'),CONTRACT)
        self.assertEqual(r['status'],'NO_FINDINGS')
    def test_unknown_include_fails_closed(self):
        self.assertEqual(analyze(FIXED+'[+include] fragment.build\n')['status'],'INCOMPLETE')
    def test_variables_fail_closed(self):
        self.assertEqual(analyze(FIXED+'${EXTRA}\n')['status'],'INCOMPLETE')
    def test_external_script_fails_closed(self):
        self.assertEqual(analyze(FIXED+'[+script] other=script.txt\n')['status'],'INCOMPLETE')
    def test_unclosed_block(self):
        self.assertIn('B001',codes(analyze(FIXED+'note={\nunfinished\n')))
    def test_multiple_attribute_groups_rejected(self):
        self.assertIn('B001',codes(analyze(FIXED+'[uid=0] [gid=0] foo\n')))
    def test_inline_data_not_executed(self):
        self.assertEqual(analyze(FIXED+'/etc/note={\n<script>alert(1)</script>\n}\n',CONTRACT)['status'],'NO_FINDINGS')
    def test_global_prefix_and_local_override(self):
        r=analyze(FIXED+'[prefix=opt]\nfirst\n[prefix=etc] second\nthird\n')
        self.assertEqual([e['target'] for e in r['inventory'][-3:]],['/opt/first','/etc/second','/opt/third'])
    def test_missing_bootstrap_programs(self):
        r=analyze(FIXED.replace('startup-x86','wrong').replace('procnto-smp-instr','wrong2'))
        self.assertTrue({'Q101','Q102'}<=codes(r))
    def test_invalid_contracts(self):
        for c in ({'services':[]},{'wait_budget_seconds':float('nan')},{'services':{'x':{'provides':['relative']}}},{'typo':1}):
            with self.subTest(c=c),self.assertRaises(ValueError):analyze(FIXED,c)
    def test_no_path_never_claims_clean(self):
        self.assertEqual(analyze(FIXED.replace('PATH=/proc/boot:/bin',''),CONTRACT)['status'],'INCOMPLETE')
    def test_elf_mismatch_and_path_escape(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for name in ('libc.so','ldqnx-64.so.2','robot-state-service','robot-panel'):
                b=bytearray(64);b[:6]=b'\x7fELF\x02\x01';b[18:20]=(183).to_bytes(2,'little');(root/name).write_bytes(b)
            r=analyze(FIXED,CONTRACT,root)
            self.assertEqual(sum(f['code']=='H004' for f in r['findings']),4)
            r=analyze(FIXED+'out=../outside\n',CONTRACT,root)
            self.assertIn('H001',codes(r))
    def test_elf_arch_match_is_not_abi_claim(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for name in ('libc.so','ldqnx-64.so.2','robot-state-service','robot-panel'):
                b=bytearray(64);b[:6]=b'\x7fELF\x02\x01';b[18:20]=(62).to_bytes(2,'little');(root/name).write_bytes(b)
            r=analyze(FIXED,CONTRACT,root)
            self.assertEqual(r['status'],'NO_FINDINGS');self.assertIn('no mkifs',r['scope'])
    def test_cli_exit_contract(self):
        for file,rc in [('robot-broken.build',1),('robot-fixed.build',0),('unsupported.build',2),('absent.build',3)]:
            r=subprocess.run([sys.executable,'-m','bootlens','examples/'+file,'--contract','examples/robot-contract.json','--json'],cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(r.returncode,rc,r.stderr)
    def test_attribute_type_errors_are_diagnostics(self):
        for extra in ('[+prefix] a','[+mount] a','[external=yes] x','[+virtual] b'):
            with self.subTest(extra=extra):self.assertIn('B001',codes(analyze(FIXED+'\n'+extra)))
    def test_multiple_bootstrap_incomplete(self):
        self.assertEqual(analyze(FIXED+'[virtual=aarch64le] b={\nstartup-demo\nprocnto-smp-instr\n}\n')['status'],'INCOMPLETE')
    def test_deterministic_report(self):
        self.assertEqual(analyze(FIXED,CONTRACT),analyze(FIXED,CONTRACT))

if __name__=='__main__':unittest.main()
