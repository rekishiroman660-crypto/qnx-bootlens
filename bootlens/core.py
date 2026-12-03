"""BootLens: conservative preflight analysis of a documented mkifs subset.
Never executes buildfile commands or expands host environment variables.
"""
from __future__ import annotations
import hashlib
import json
import math
import posixpath as pp
import re
import shlex
from pathlib import Path

DOC = 'https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html'
INTERNAL = {'display_msg', 'procmgr_symlink', 'reopen', 'waitfor'}
FILE_ATTRS = {'virtual', 'physical', 'script', 'prefix', 'mount', 'type', 'uid', 'gid', 'perms', 'optional', 'search', 'raw', 'keepsection', 'keeplinked', 'compress', 'module'}
MODIFIERS = {'external', 'session', 'critical', 'argv0', 'cpu', 'pri'}

def tokens(s):
    return shlex.split(s, comments=False, posix=True)

def attrs(line):
    result = {}
    if re.match(r'^\[[^]]*\]\s*\[', line):
        raise ValueError('Combine attributes in one bracket group')
    while line.startswith('['):
        end = line.find(']')
        if end < 0:
            raise ValueError('Unclosed attribute list')
        for item in tokens(line[1:end]):
            if item[0:1] in ('+', '-'):
                result[item[1:]] = item[0] == '+'
            elif '=' in item:
                k, v = item.split('=', 1)
                result[k] = v
            else:
                raise ValueError('Unsupported attribute token: ' + item)
        line = line[end + 1:].strip()
    bool_names={'script','optional','raw','keeplinked','external','session','critical'}
    value_names={'virtual','physical','prefix','mount','type','uid','gid','perms','search','keepsection','module','argv0','cpu','pri'}
    for k,v in result.items():
        if k in bool_names and not isinstance(v,bool):
            raise ValueError(k+' requires a + or - modifier')
        if k in value_names and not isinstance(v,str):
            raise ValueError(k+' requires an explicit value')
    return result, line

def comment(s):
    # Buildfile comments begin at # preceded by whitespace; quotes protect text.
    quote = None
    escaped = False
    for i, c in enumerate(s):
        if escaped:
            escaped = False
            continue
        if c == '\\':
            escaped = True
        elif c in "\"'":
            if quote == c:
                quote = None
            elif quote is None:
                quote = c
        elif c == '#' and quote is None and (i == 0 or s[i-1].isspace()):
            return s[:i].strip()
    return s.strip()

def validate_contract(contract):
    if not isinstance(contract, dict) or set(contract) - {'services', 'wait_budget_seconds'}:
        raise ValueError('Contract must contain only services and wait_budget_seconds')
    services = contract.get('services', {})
    if not isinstance(services, dict):
        raise ValueError('services must be an object keyed by command name')
    for name, spec in services.items():
        if not isinstance(name, str) or not name or not isinstance(spec, dict):
            raise ValueError('Invalid service entry')
        if set(spec) - {'provides', 'requires', 'long_running'}:
            raise ValueError('Unknown service property: ' + name)
        for key in ('provides', 'requires'):
            paths = spec.get(key, [])
            if not isinstance(paths, list) or any(not isinstance(x, str) or not x.startswith('/') for x in paths):
                raise ValueError(key + ' must be a list of absolute target paths')
        if 'long_running' in spec and not isinstance(spec['long_running'], bool):
            raise ValueError('long_running must be boolean')
    budget = contract.get('wait_budget_seconds', 30)
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not math.isfinite(budget) or budget < 0:
        raise ValueError('wait_budget_seconds must be finite and nonnegative')
    return contract

def analyze(text, contract=None, host_root=None):
    contract = validate_contract({} if contract is None else contract)
    findings, entries, events, bootstrap = [], [], [], []
    def add(code, severity, line, message, fix):
        findings.append(dict(code=code, severity=severity, line=line, message=message, fix=fix, source=DOC))
    def unsupported(line, reason):
        add('C001', 'coverage', line, reason, 'Simplify to the supported subset or review with mkifs; no clean verdict is issued.')
    state = {'prefix': 'proc/boot', 'mount': '/', 'type': 'file'}
    block = None
    script_id = 0
    for n, raw in enumerate(text.splitlines(), 1):
        if block:
            if raw.strip() == '}':
                if block['kind'] == 'data':
                    pass
                block = None
                continue
            if block['kind'] == 'data':
                continue
            body = comment(raw)
            if body:
                if '\\' in body:
                    unsupported(n,'Inline escape processing is outside the supported subset')
                block['body'].append((n, body))
            continue
        line = comment(raw)
        if not line:
            continue
        try:
            a, rest = attrs(line)
            unknown = set(a) - FILE_ATTRS
            if unknown:
                unsupported(n, 'Unmodeled mkifs attributes: ' + ', '.join(sorted(unknown)))
            effective = state | a
            if not rest:
                state.update(a)
                continue
            if '$' in rest or '$' in str({k:v for k,v in effective.items() if k in ('prefix','mount','type')}):
                unsupported(n, 'Unexpanded variable in target/source declaration')
            if '\\' in rest:
                unsupported(n, 'Buildfile escapes/continuations are not modeled')
            inline = re.fullmatch(r'(.+?)\s*=\s*\{', rest)
            if inline:
                name = inline.group(1).strip()
                if 'virtual' in a or a.get('physical'):
                    if bootstrap:
                        unsupported(n,'Multiple bootstrap blocks are not supported')
                    kind, body = 'bootstrap', bootstrap
                elif effective.get('script'):
                    script_id += 1
                    kind, body = 'script', []
                    events.append({'script': script_id, 'body': body})
                else:
                    kind, body = 'data', []
                if len(tokens(name)) != 1:
                    raise ValueError('Expected one inline target name')
                block = {'kind':kind, 'body':body}
                if kind == 'bootstrap':
                    state['arch'] = str(a.get('virtual', 'physical')).split(',')[0]
                if kind == 'data':
                    entries.append(dict(target=target_path(name,effective,False), source='<inline>', type='file', line=n))
                continue
            if '{' in rest or '}' in rest:
                raise ValueError('Inline braces must be on separate boundary lines')
            if effective.get('script'):
                unsupported(n, 'External script contents are not loaded; use inline +script for analysis')
            if '=' in rest:
                dest, src = (x.strip() for x in rest.split('=', 1))
                explicit = True
            else:
                dest = src = rest
                explicit = False
            if len(tokens(dest)) != 1 or len(tokens(src)) != 1:
                raise ValueError('Expected one target and one source')
            dest, src = tokens(dest)[0], tokens(src)[0]
            typ = effective.get('type', 'file')
            if typ not in ('file','dir','link','fifo'):
                unsupported(n, 'Unmodeled file type: ' + str(typ))
            entries.append(dict(target=target_path(dest,effective,not explicit), source=src, type=typ, line=n))
        except ValueError as exc:
            add('B001','error',n,str(exc),'Correct the buildfile syntax at this line.')
    if block:
        add('B001','error',len(text.splitlines()),'Unclosed inline block','Add the closing brace on its own line.')
    if not bootstrap:
        unsupported(1,'No inline bootstrap; this version analyzes bootable IFS buildfiles')
    arch = state.get('arch','unknown')
    if arch not in ('x86_64','aarch64le'):
        unsupported(1,'Architecture is not explicitly x86_64 or aarch64le')
    boot_commands=[]
    env = {}
    for n, line in bootstrap:
        try:
            a, rest = attrs(line)
            if set(a) - {'module','keeplinked'}:
                unsupported(n,'Unmodeled bootstrap attributes')
            ts = tokens(rest)
            while ts and re.match(r'^[A-Za-z_][A-Za-z_0-9]*=',ts[0]):
                k,v=ts.pop(0).split('=',1); env[k]=v
            if ts:
                boot_commands.append(ts[0])
        except ValueError:
            unsupported(n,'Bootstrap command could not be parsed')
    if bootstrap and not any(pp.basename(x).startswith('startup-') for x in boot_commands):
        add('Q101','error',1,'Bootstrap has no startup-* program','Use the startup program supplied by the target BSP.')
    if bootstrap and not any(pp.basename(x).startswith('procnto') for x in boot_commands):
        add('Q102','error',1,'Bootstrap has no procnto kernel/process manager','Include the appropriate QNX 8.0 procnto binary.')
    inventory={}
    links={}
    for e in entries:
        if e['target'] in inventory:
            add('Q103','warning',e['line'],'Duplicate image target: '+e['target'],'Review which declaration should own this image path.')
        inventory[e['target']]=e
        if e['type']=='link':
            links[e['target']]=pp.normpath(pp.join(pp.dirname(e['target']),e['source']))
    def resolve(path, runtime_links=None):
        path=pp.normpath(path)
        seen=set(); all_links=links | (runtime_links or {})
        for _ in range(64):
            if path in seen: return None
            seen.add(path)
            # Prefix links also apply to nested paths.
            matches=[k for k in all_links if path==k or path.startswith(k+'/')]
            if matches:
                k=max(matches,key=len)
                path=pp.normpath(all_links[k]+path[len(k):]); continue
            return path if path in inventory and inventory[path]['type'] in ('file','fifo','dir') else None
        return None
    for path in links:
        if resolve(path) is None:
            add('Q104','warning',inventory[path]['line'],'IFS symlink unresolved or cyclic: '+path,'Include the destination or document a filesystem mounted at runtime.')
    script_lines=[]
    for group in events:
        script_lines.extend(group['body'])
    timeline=[]; runtime_links={}; launched=set(); waited=set(); total_wait=0.0
    defaults={}; services=contract.get('services',{})
    for n,line in script_lines:
        try:
            a,rest=attrs(line)
            if set(a)-MODIFIERS:
                unsupported(n,'Unmodeled startup modifiers: '+', '.join(sorted(set(a)-MODIFIERS)))
            if not rest:
                defaults.update(a); continue
            mods=defaults|a
            ts=tokens(rest)
            env_updates={}
            while ts and re.match(r'^[A-Za-z_][A-Za-z_0-9]*=',ts[0]):
                k,v=ts.pop(0).split('=',1); env_updates[k]=v
            if not ts:
                env.update(env_updates); continue
            local_env=env|env_updates
            cmd=ts[0]; args=ts[1:]; bg=bool(args and args[-1]=='&')
            if bg: args=args[:-1]
            # shlex removes quotes; scan original to avoid treating quoted messages as shell operators.
            stripped=re.sub(r'"[^"\\]*(?:\\.[^"\\]*)*"|\x27[^\x27]*\x27','',rest)
            if re.search(r'[|<>;`]|&&|\$\(',stripped) or cmd in ('if','for','while','case'):
                add('Q201','error',n,'Shell syntax in a procnto startup script','Use native script commands or invoke an explicitly packaged shell script.')
            if '$' in cmd or '$' in local_env.get('PATH',''):
                unsupported(n,'Variable-dependent command lookup is not modeled')
            internal=cmd in INTERNAL and not mods.get('external',False)
            event=dict(line=n,command=cmd,args=args,background=bg,internal=internal,wait_seconds=0,provides=[],requires=[])
            timeline.append(event)
            if internal:
                if cmd=='procmgr_symlink':
                    if len(args)!=2 or any(not x.startswith('/') for x in args):
                        unsupported(n,'procmgr_symlink requires two absolute paths in this analyzer')
                    else:
                        runtime_links[pp.normpath(args[1])]=pp.normpath(args[0])
                elif cmd in ('waitfor','reopen'):
                    path=args[0] if args else '/dev/console'
                    if cmd=='waitfor' and not args:
                        raise ValueError('waitfor requires a pathname')
                    wait=args[1] if len(args)>1 else '5.0'
                    if len(args)>2 or not re.fullmatch(r'\d+(?:\.\d)?',wait):
                        raise ValueError('Internal wait expects nonnegative seconds with at most one decimal')
                    timeout=float(wait); total_wait+=timeout; event['wait_seconds']=timeout
                    providers=[name for name,spec in services.items() if path in spec.get('provides',[])]
                    if providers and not any(x in launched for x in providers):
                        add('Q301','warning',n,'Wait occurs before declared provider starts: '+path,'Start the contract-defined provider before this wait.')
                    if not bg and timeout>0 and (not providers or any(x in launched for x in providers)):
                        waited.add(path)
                    if bg:
                        add('Q302','warning',n,'Background wait does not serialize later commands','Run waitfor/reopen in foreground to create a synchronization point.')
                continue
            if any(pp.basename(e['target'])=='libc.so' for e in entries) and resolve('/usr/lib/ldqnx-64.so.2',runtime_links) is None:
                add('Q206','warning',n,'QNX runtime linker path unresolved at this launch','If dynamically linked, provide the runtime linker before this command; static linkage is not inferred.')
            path_env=local_env.get('PATH')
            if '/' in cmd:
                candidates=[cmd] if cmd.startswith('/') else []
                if not candidates: unsupported(n,'Relative command paths depend on runtime working directory')
            elif path_env is not None:
                if any(not p.startswith('/') for p in path_env.split(':')):
                    unsupported(n,'PATH contains empty or relative components')
                candidates=[pp.join(p,cmd) for p in path_env.split(':') if p.startswith('/')]
            else:
                candidates=[]
                unsupported(n,'No explicit PATH: bootfile _CS_PATH is outside this analysis')
            present=any(resolve(p,runtime_links) is not None and inventory[resolve(p,runtime_links)]['type']=='file' for p in candidates)
            if candidates and not present:
                add('Q202','warning',n,'Executable not found in declared image: '+cmd,'Add its image entry, correct PATH, or verify the filesystem supplying it is mounted before use.')
            spec=services.get(cmd, services.get(pp.basename(cmd),{}))
            name=cmd if cmd in services else pp.basename(cmd)
            event['provides']=spec.get('provides',[]); event['requires']=spec.get('requires',[])
            if spec.get('long_running') and not bg:
                add('Q303','warning',n,'Contract-defined long-running service is in foreground: '+cmd,'Add & if the service does not self-daemonize or exit; otherwise revise the contract.')
            for path in spec.get('requires',[]):
                if path not in waited and resolve(path,runtime_links) is None:
                    add('Q304','warning',n,'Consumer lacks a preceding synchronization point: '+path,'After the provider starts, use foreground waitfor/reopen before this consumer.')
            launched.add(name)
        except ValueError as exc:
            add('B001','error',n,str(exc),'Correct startup script arguments at this line.')
    if any(pp.basename(e['target'])=='libc.so' for e in entries) and resolve('/usr/lib/ldqnx-64.so.2',runtime_links) is None:
        add('Q203','warning',1,'libc.so is listed but the QNX 8 runtime linker path is unresolved','Provide /usr/lib/ldqnx-64.so.2 directly or via procmgr_symlink before dynamic executables run.')
    budget=contract.get('wait_budget_seconds',30)
    if total_wait>budget:
        add('Q305','warning',1,f'Configured wait ceilings total {total_wait:g}s, exceeding {budget:g}s budget','Review timeouts; this sum is not measured boot time and excludes process execution.')
    host_checks=[]
    if host_root:
        root=Path(host_root).resolve()
        for e in entries:
            if e['source']=='<inline>' or e['type']!='file': continue
            p=(root/e['source'].lstrip('/')).resolve()
            if not p.is_relative_to(root):
                add('H001','error',e['line'],'Host source escapes the supplied root','Use a path contained within the artifact root.'); continue
            result={'source':e['source'],'target':e['target'],'exists':p.is_file()}
            host_checks.append(result)
            if not p.is_file():
                add('H002','error',e['line'],'Source absent from explicit host root: '+e['source'],'Populate the root with exact source paths; SDK search expansion is not performed.'); continue
            with p.open('rb') as f: header=f.read(20)
            result['bytes']=p.stat().st_size
            if header[:4]==b'\x7fELF':
                if len(header)<20 or header[4]!=2 or header[5] not in (1,2):
                    add('H003','error',e['line'],'Invalid or non-ELF64 source','Use a 64-bit target artifact.'); continue
                machine=int.from_bytes(header[18:20], 'little' if header[5]==1 else 'big')
                result['elf_machine']=machine
                expected={'x86_64':62,'aarch64le':183}.get(arch)
                if machine!=expected or header[5]!=1:
                    add('H004','error',e['line'],f'ELF architecture mismatch: machine={machine}, buildfile={arch}','Use the matching little-endian target artifact. ELF machine alone does not establish QNX ABI compatibility.')
    findings.sort(key=lambda x:(x['line'],x['code'],x['message']))
    counts={s:sum(f['severity']==s for f in findings) for s in ('error','warning','coverage')}
    status='INCOMPLETE' if counts['coverage'] else ('ISSUES' if counts['error'] or counts['warning'] else 'NO_FINDINGS')
    return dict(tool='BootLens',version='1.0.0',qnx_version='8.0',status=status,counts=counts,architecture=arch,source_sha256=hashlib.sha256(text.encode()).hexdigest(),findings=findings,inventory=entries,timeline=timeline,wait_ceiling_seconds=round(total_wait,3),host_checks=host_checks,scope='Static host analysis only; no mkifs build, target execution, ABI proof or boot-time measurement.')

def target_path(dest, a, basename):
    if basename: dest=pp.basename(dest)
    if dest.startswith('/'):
        # Explicit absolute destination is relative to the IFS mount, not prefix.
        return pp.normpath(pp.join(a.get('mount','/'),dest.lstrip('/')))
    return pp.normpath(pp.join(a.get('mount','/'),a.get('prefix','proc/boot'),dest))

def text_report(r):
    lines=[f"BootLens 1.0 | QNX 8.0 | {r['architecture']} | {r['status']}",f"{len(r['inventory'])} image entries | {len(r['timeline'])} boot actions | configured waits <= {r['wait_ceiling_seconds']:g}s",r['scope'],'']
    for f in r['findings']:
        lines += [f"L{f['line']:03} {f['severity'].upper():8} {f['code']}  {f['message']}", '      Fix: '+f['fix']]
    if not r['findings']: lines.append('No findings within the supported static checks.')
    return '\n'.join(lines)+'\n'
