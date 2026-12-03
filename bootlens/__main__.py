import argparse
import json
import sys
from pathlib import Path
from .core import analyze, text_report

def main():
    p=argparse.ArgumentParser(description='Preflight QNX 8.0 mkifs buildfiles on a Linux host')
    p.add_argument('buildfile',nargs='?')
    p.add_argument('--contract',type=Path)
    p.add_argument('--host-root',type=Path,help='Explicit artifact root; no SDK search expansion')
    p.add_argument('--brief',action='store_true',help='Compact findings for terminal review')
    p.add_argument('--json',action='store_true',help='Machine-readable result')
    p.add_argument('--serve',action='store_true',help='Open local web interface on 127.0.0.1')
    p.add_argument('--port',type=int,default=8765)
    args=p.parse_args()
    if args.serve:
        from .server import serve
        serve(args.port); return 0
    if not args.buildfile: p.error('Provide a buildfile or --serve')
    try:
        text=Path(args.buildfile).read_text()
        contract=json.loads(args.contract.read_text()) if args.contract else None
        result=analyze(text,contract,args.host_root)
    except (OSError,ValueError) as exc:
        print('BootLens input error: '+str(exc),file=sys.stderr); return 3
    report=text_report(result)
    if args.brief:
        report='\n'.join(x for x in report.splitlines() if not x.startswith('      Fix:'))+'\n'
    print(json.dumps(result,indent=2) if args.json else report,end='\n' if args.json else '')
    return 2 if result['status']=='INCOMPLETE' else int(result['status']=='ISSUES')

if __name__=='__main__': sys.exit(main())
