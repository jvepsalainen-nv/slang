"""Monitor published STI event logs for repeated assignments without progress."""
import csv
import json
import re

# A trained STI batch can log thousands of native selectors in one CSV field.
csv.field_size_limit(8 * 1024 * 1024)


class Watch:
    def __init__(self,stem,events):
        self.stem=stem;self.events=events;self.pos=0;self.logpos=0;self.last=None;self.repeat=0;self.errors=0

    def stop(self,reason,item=None):
        p=self.stem.with_suffix(".stop-request.json")
        if not p.exists():p.write_text(json.dumps(dict(reason=reason,item=item,benchmark_eligible=False)))

    def __call__(self):
        if self.events.exists():
            with self.events.open("rb") as f:
                f.seek(self.pos)
                for line in f:
                    if not line.endswith(b"\n"):break
                    self.pos+=len(line)
                    r=next(csv.reader([line.decode("utf-8",errors="replace")]))
                    if len(r)!=3:continue
                    if r[1]=="test":self.repeat=0;self.last=None
                    if r[1]=="batch_start" and " files=1 " in r[2]:
                        key=r[2].partition(" items=[")[2]
                        self.repeat=self.repeat+1 if self.last==key else 1;self.last=key
                        if self.repeat>=12:
                            item=re.fullmatch(r"(.+)\([0-9.]+s\)\]",key)
                            self.stop("12 repeated single-case assignments without a new test verdict: "+key,
                                      item.group(1) if item else None)
        log=self.stem.with_suffix(".log")
        if log.exists():
            with log.open("rb") as f:
                f.seek(self.logpos);msg=f.read().decode(errors="replace").lower();self.logpos=f.tell()
                self.errors+=msg.count("os error 206")+msg.count("filename or extension is too long")
                if self.errors>=4:self.stop("repeated Windows command-line length failures in native batch startup")
