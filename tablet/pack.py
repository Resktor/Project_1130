"""Build a clean Android course archive, excluding secrets, logs and student records."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import os
os.chdir(Path(__file__).parent)
root=Path("..")
archive = Path("src/main/assets/course.zip")
archive.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(archive,"w",ZIP_DEFLATED) as bundle:
    for f in (root/"backend/app").glob("*.py"):
        code=f.read_text()
        code=code.replace(".errors(include_input=False)", ".errors()")
        # Pure-Python pydantic 1 on Android. Convert v2 validation calls in this copy only.
        code=code.replace(".model_dump(", ".dict(").replace(".model_validate_json(", ".parse_raw(").replace(".model_copy(", ".copy(")
        code=code.replace('pattern=r"\\S"', 'regex=r"(?s).*\\S"')
        code="\n".join(line.replace("_length=", "_items=") if ': list[' in line and 'Field(' in line else line for line in code.splitlines())+"\n"
        if f.name=="writing_dialogue.py":
            code=code.replace("from pydantic import BaseModel", "from pydantic import validator, BaseModel").replace("Field(default_factory=dict, max_length=12)",'''Field(default_factory=dict)
    @validator("draft")
    def bounded_draft(cls, value):
        if len(value)>12: raise ValueError("draft")
        return value''')
        bundle.writestr("backend/app/"+f.name,code)
    for name in ("social.json","unit1_kb.json"):
        bundle.write(root/"backend/kb"/name,"backend/kb/"+name)
    web=root/"frontend/dist"
    for folder in ("assets","social","vision"):
        for f in (web/folder).rglob("*"):
            if f.is_file():bundle.write(f,"frontend/public/"+str(f.relative_to(web)))
    bundle.writestr("frontend/public/index.html",(web/"index.html").read_text().replace("<head>",'<head><meta name="tablet-agent" content="android">'))
