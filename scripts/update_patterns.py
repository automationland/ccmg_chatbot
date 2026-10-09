from pathlib import Path

p = Path("app/agents/helpers/patterns.py")
content = p.read_text(encoding="utf-8")

old_kdbds = '        r"(?:Luật\\s+)?[Kk]inh\\s+doanh\\s+[Bb]ất\\s+động\\s+sản(?:\\s*2023)?|LKDBDS2023",'
new_kdbds = '        r"(?:Luật\\s+)?(?:[Kk]inh\\s+doanh\\s+[Bb]ất\\s+động\\s+sản|KDBĐS|KDBDS)(?:\\s*2023)?|LKDBDS(?:\\s*2023)?",'

if old_kdbds in content:
    content = content.replace(old_kdbds, new_kdbds)
    p.write_text(content, encoding="utf-8")
    print("Updated patterns.py successfully!")
else:
    print("Target string not found, check lines:")
    for line in content.splitlines()[8:14]:
        print(repr(line))
