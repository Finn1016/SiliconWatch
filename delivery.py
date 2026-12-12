"""Copy one complete local report set as an immutable ZIP."""
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED


def bundle(dashboard):
    dashboard=Path(dashboard)
    dest=dashboard.with_name(dashboard.stem+"-bundle-"+uuid4().hex[:8]+".zip")
    with ZipFile(dest,"x",ZIP_DEFLATED) as z:
        z.write(dashboard,"index.html")
        for suffix in (".csv","-trends.csv","-budget.html","-candidates.html"):
            part=dashboard.with_name(dashboard.stem+suffix)
            if part.is_file():
                z.write(part,part.name)
    return dest
