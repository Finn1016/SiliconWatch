"""Copy one complete local report set as an immutable ZIP."""
import sys
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED


def bundle(dashboard):
    dashboard=Path(dashboard)
    dest=dashboard.with_name(dashboard.stem+"-bundle-"+uuid4().hex[:8]+".zip")
    with ZipFile(dest,"x",ZIP_DEFLATED) as z:
        z.write(dashboard,"index.html")
        missing=[]
        for suffix in (".csv","-groups.csv","-trends.csv","-budget.html","-candidates.html"):
            part=dashboard.with_name(dashboard.stem+suffix)
            if part.is_file():
                z.write(part,part.name)
            else:
                missing.append(part.name)
        if missing:
            message="报表未包含以下文件（无对应数据或文件缺失）："+"、".join(missing)
            z.writestr("missing.txt",message+"\n")
            print(message,file=sys.stderr)
    return dest
