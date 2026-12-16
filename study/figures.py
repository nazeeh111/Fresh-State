"""Generate the paper tables and vector figures from the sealed, model-free analysis."""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
from statistics import median

from .analyze import EVIDENCE, Intervals, require, supplements, validated
from .choice import ROOT, key, records
from .design import verify, pool
from .granularity import validate, OUT, STAGES
from .loop import BRANCHES, TEST_ARMS
from .windows import summary as window_summary

PAPER = ROOT / "paper"
LABELS = {
    "fresh": "Fresh script", "unmanaged": "Unmanaged", "notice": "Notice", "reset": "Reset",
    "text": "Text", "selective": "Selective", "fresh_guard": "Fresh guard", "use_only": "Use only",
    "unchanged": "Unchanged", "irrelevant": "Unrelated note", "caller": "Caller before use",
    "concurrent": "Caller after use", "live": "Cold start", "all": "All conditions",
    "cold": "Initial index", "docs": "Markdown added", "new_noncaller": "Unrelated Python file",
    "new_caller": "New caller", "modified": "Modified caller"
}


def number(value, places=1):
    return f"{value:.{places}f}"


def pct(x):
    return number(100*x)


def signed(x):
    return ("+" if x > 1e-9 else "") + pct(0 if abs(x)<1e-9 else x)


def ci(values, scale=100):
    return r"$[" + number(scale*values[1]) + r",\, " + number(scale*values[2]) + "]$"


def rows(data):
    body = "\n".join(" & ".join(map(str, vals)) + r" \\" for vals in data)
    return "\\def\\reportrows{%\n" + body + "%\n}\n"


def components_table():
    systems = supplements()["components"]
    result = []
    for case,label in [
        ("unchanged","Unchanged"), ("irrelevant","Documentation changed"),
        ("matching_no_call","New file without call"), ("changed_file","New call in existing file"),
        ("new_caller","New file with call"), ("concurrent","Caller after lookup")]:
        a, b = (systems[name][case] for name in ("Unharnessed","strata"))
        result.append([label, a["hit"], f"{a['success']}/3", "", b["hit"], f"{b['success']}/3"])
    return rows(result)


def pooled_table(data):
    all_groups = data["groups"]
    result = []
    for arm in TEST_ARMS:
        a = all_groups["all/all"]["arms"][arm]
        fam = [all_groups[m+"/all"]["arms"][arm]["passed"] for m in ("SMOL", "QWEN")]
        result.append([LABELS[arm], *fam, a["passed"], pct(a["completion"][0]), ci(a["completion"]),
                       a["zero_reuse"], a["retries"]])
    return rows(result)


def costs_table(data):
    results = []
    for arm, m in [(a,data["groups"]["all/all"]["arms"][a]) for a in TEST_ARMS]:
        results.append([LABELS[arm], number(m["tokens"][0]), number(m["tools"][0], 2),
                        number(m["serial"][0]), m["recomputed"], m["equal"],
                        m["wrong_use"], m["wrong_edit"], m["harmful"]])
    return rows(results)


def contrast_table(data):
    results = []
    for arm in TEST_ARMS:
        if arm == "selective":
            continue
        m = data["groups"]["all/all"]["selective_minus"][arm]
        results.append([LABELS[arm], m["wins"], m["losses"], "$"+signed(m["delta"][0])+"$",
                        ci(m["delta"]), number(m["token_delta"][0]), ci(m["token_delta"], 1)])
    return rows(results)


def grid_table(data):
    results = []
    for cond in BRANCHES:
        g = data["groups"]["all/"+cond]["arms"]
        results.append([LABELS[cond]]+[g[a]["passed"] for a in TEST_ARMS])
    return rows(results)


def steps_table(data):
    results = []
    for a in ("unmanaged", "fresh", "selective", "fresh_guard"):
        m = data["groups"]["all/all"]["arms"][a]
        results.append([LABELS[a]] + [pct(m["by_step"][str(j)][0])+r"\, "+ci(m["by_step"][str(j)])
                                      for j in (1,2,3)])
    return rows(results)


def serial_table(data):
    output = []
    for row in data["serial_sensitivity"]:
        p = row["completion"]
        d = row["selective_minus"]["unmanaged"]["delta"]
        output.append([number(row["seconds"], 2), *[pct(p[a][0]) for a in
                       ("unmanaged", "fresh", "fresh_guard", "selective")],
                       "$"+signed(d[0])+"$", ci(d)])
    return rows(output)


def index_measurements(tasks):
    raw=list(records(OUT))
    times=validate(raw, tasks)
    intervals=Intervals([t["key"] for t in tasks])
    for stage in STAGES:
        diffs=[]
        for task in intervals.ids:
            def cpu(engine):
                return median(x["cpu_ns"] for row in raw if row["task"] == task
                              for x in row["rows"] if x["stage"] == stage and x["engine"] == engine)
            diffs.append((cpu("whole") - cpu("file")) / 1e6)
        times[stage]["mean_cpu_saved_ms"] = intervals.vector(tuple(diffs))
    return times


def index_table(index):
    output = []
    for stage in STAGES:
        d = index[stage]
        output.append([LABELS[stage], *[number(d[a]["median_cpu_ms"]) for a in ("script", "whole", "file")],
                       d["whole"]["parsed"],d["file"]["parsed"],
                       number(d["median_whole_over_file"], 2),d["faster_files"]])
    return rows(output)


class Drawing:
    def __init__(self, w, h):
        self.lines = [r"\begingroup\setlength{\unitlength}{1pt}\sffamily\footnotesize",
                      rf"\begin{{picture}}({w},{h})"]

    def put(self, x, y, obj):
        self.lines.append(rf"\put({x:.2f},{y:.2f}){{{obj}}}")

    def text(self, x, y, text, align="c", color="ink"):
        self.put(x, y, rf"\makebox(0,0)[{align}]{{\color{{{color}}}{text}}}")

    def rule(self, x, y, w, h=.45, color="rulegray"):
        self.put(x,y,rf"\color{{{color}}}\rule{{{w:.2f}pt}}{{{h:.2f}pt}}")

    def connect(self, x1, y1, x2, y2, color="ink"):
        self.lines.append(rf"{{\color{{{color}}}\linethickness{{.7pt}}\qbezier"
                          rf"({x1:.2f},{y1:.2f})({(x1+x2)/2:.2f},{(y1+y2)/2:.2f})"
                          rf"({x2:.2f},{y2:.2f})}}")

    def dot(self,x,y,color,diameter=4):
        self.put(x,y,rf"\color{{{color}}}\circle*{{{diameter}}}")

    def tex(self):
        return "\n".join(self.lines+[r"\end{picture}\endgroup",""])


def effects(data):
    picture=Drawing(447, 168)
    parts = [("all/"+c, LABELS[c]) for c in ("all", *BRANCHES)]
    parts += [("SMOL/all","SmolLM2"),("QWEN/all","Qwen3")]
    intervals = [data["groups"][name]["selective_minus"]["unmanaged"]["delta"] for name,_ in parts]
    left = min(-10, 10*math.floor(10*min(x[1] for x in intervals)))
    right = max(20, 10*math.ceil(10*max(x[2] for x in intervals)))
    scaled = lambda v: 111 + (v-left)*213/(right-left)
    step = 10 if right-left <=70 else 20
    for x in range(0, right+1, step):
        picture.rule(scaled(x),19,.65,133,"ink" if x==0 else "rulegray")
        picture.text(scaled(x),9,str(x))
    for x in range(-step, left-1, -step):
        picture.rule(scaled(x),19,.5,133)
        picture.text(scaled(x),9,"$"+str(x)+"$")
    picture.text(0,161,r"\textbf{Paired sample}","l")
    picture.text(216,161,r"\textbf{Gain in percentage points}")
    picture.text(447,161,r"\textbf{Estimate and 95\% interval}","r")
    picture.rule(0,153,447)
    picture.rule(0,131,447)
    picture.rule(0,52,447)
    for i,((_,label),values) in enumerate(zip(parts,intervals)):
        y = 141 - 15*i - (4 if i>=1 else 0) - (4 if i>=6 else 0)
        p,lo,hi = [scaled(100*x) for x in values]
        color="ink" if i==0 else "teal" if i<=5 else "rust"
        picture.text(0,y,r"\textbf{"+label+"}" if i==0 else label, "l")
        if hi-lo > .1:
            picture.rule(lo,y-.6,hi-lo,1.2,color)
            for end in [lo,hi]:
                picture.rule(end,y-2,.7,4,color)
        picture.dot(p,y,color,5)
        picture.text(447,y,"$"+signed(values[0])+r"$\quad "+ci(values),"r")
    return picture.tex()


def budget_plot(data):
    picture=Drawing(447, 160)
    for j,(model, label) in enumerate((("SMOL","SmolLM2"),("QWEN","Qwen3"))):
        base=26+j*226
        picture.text(base,151,r"\textbf{"+label+"}","l")
        height=lambda pct:36+100*pct
        xpos=lambda b:base+191*(int(b)-100)/500
        for y in (0, .25, .5, .75, 1):
            picture.text(base-6,height(y),str(int(y*100)), "r")
            picture.rule(base,height(y),191)
        for x in (100,200,300,400,500,600):
            picture.text(xpos(x),26,str(x))
        for a,c,d in [("unmanaged","rust",-1.8),("selective","teal",1.8)]:
            previous=None
            values=data["groups"][model+"/all"]["arms"][a]["by_token"]
            for cap,v in sorted(values.items(), key=lambda t:int(t[0])):
                x=xpos(cap)+d
                mid,lo,hi=map(height,v)
                if previous is not None:
                    picture.connect(*previous, x,mid,c)
                picture.rule(x-.32,lo,.64,max(.1,hi-lo),c)
                for y in (lo,hi):
                    picture.rule(x-1.8,y,3.6,.6,c)
                if a=="unmanaged":
                    picture.rule(x-1.9,mid-1.9,3.8,3.8,c)
                else:
                    picture.dot(x,mid,c)
                previous=x,mid
    picture.text(0,8,"Model tokens per task", "l")
    picture.rule(158,6.5,4,4,"rust")
    picture.text(168,8,"Unmanaged","l")
    picture.dot(244,8,"teal")
    picture.text(251,8,"Selective","l")
    picture.text(447,8,r"Bars show 95\% intervals", "r")
    return picture.tex()



def workload_plot(data):
    """Completion change as the combined share of early and late arrivals varies."""
    graph = Drawing(445, 149)
    x = lambda probability: 27 + 292*probability
    y = lambda effect: 32 + 131*effect
    for tick in (0, .15, .30, .45, .60, .75):
        color = "rust" if tick == .15 else "rulegray"
        graph.rule(x(0), y(tick), 292, .83 if tick == .15 else .5, color)
        graph.text(19, y(tick), str(round(tick*100)), "r", "rust" if tick == .15 else "ink")
    for tick in (0, .2, .4, .6, .8, 1):
        graph.text(x(tick), 21, str(round(tick*100)) + r"\%")
    graph.text(27, 142, r"\textbf{Completion gain in percentage points}", "l")
    graph.text(173, 6, "Tasks with an added caller")
    for control, color in (("unmanaged", "teal"), ("fresh", "ink")):
        previous = None
        for row in data["mixtures"]:
            xi = x(row["share"]) + (-1.6 if control == "unmanaged" else 1.6)
            estimate, lo, hi = [y(v) for v in row["differences"][control]]
            if previous:
                graph.connect(*previous, xi, estimate, color)
            if hi-lo > .1:
                graph.rule(xi-.35, lo, .7, hi-lo, color)
                for yj in (lo,hi):
                    graph.rule(xi-1.5, yj, 3, .6, color)
            if control == "unmanaged":
                graph.dot(xi,estimate,color)
            else:
                graph.rule(xi-1.85,estimate-1.85,3.7,3.7,color)
            previous = xi, estimate
        graph.text(330, previous[1], r"\textbf{vs. "+LABELS[control]+"}", "l", color)
    graph.text(330, y(.15), "15-point criterion", "l", "rust")
    graph.text(330, y(0), "vs. Fresh guard", "l")
    return graph.tex()


def generate(data, runtime):
    return {
        "components.tex":components_table(),
        "outcomes.tex":pooled_table(data),
        "costs.tex":costs_table(data),
        "contrasts.tex":contrast_table(data),
        "branches.tex":grid_table(data),
        "turns.tex":steps_table(data),
        "timecaps.tex":serial_table(data),
        "effects.tex":effects(data),
        "budget.tex":budget_plot(data),
        "workload.tex":workload_plot(data),
        "indexing.tex":index_table(runtime),
    }



def orders_table():
    order = json.loads((EVIDENCE / "order-summary.json").read_text())
    require(order["n"] == 768 and order["primary"] == key(verify()), "rotation results")
    output = []
    for shift, label in ((0, "Original"), (1, "By one"), (2, "By two"),
                         (3, "By three"), ("all", "Combined")):
        group = order["groups"][f"all/all/{shift}"]
        s = group["selective"]
        d = group["paired"]["delta"]
        output.append([label, s["passed"], group["unmanaged"]["passed"], s["retries"],
                       "$"+signed(d[0])+"$", ci(d), s["n"]])
    return rows(output)


def task_table(tasks):
    """Display the frozen ordering explicitly, including tasks with no improvement."""
    trials, _, _, _ = validated()
    result = io.StringIO()
    writer = csv.writer(result, lineterminator="\n")
    writer.writerow(["order", "repository", "revision", "package", "source_sha256", "files",
                     "old", "new", "per_policy", *TEST_ARMS, "gain_over_unmanaged",
                     "smol_gain", "qwen_gain"])
    for i, task in enumerate(tasks, 1):
        rows = [r for r in trials if r["task"] == task["key"]]
        def passes(arm, family=None):
            return sum(r["outcome"]["success"] for r in rows
                       if r["arm"] == arm and (family is None or r["model"] == family))
        writer.writerow([i, task["slug"], task["commit"], task["prefix"], task["digest"],
                         task["files"], task["old"], task["new"], len(rows)//len(TEST_ARMS),
                         *[passes(a) for a in TEST_ARMS],
                         *[passes("selective", m)-passes("unmanaged", m)
                           for m in (None,"SMOL","QWEN")]])
    return result.getvalue()


def package_rows(roster):
    result = []
    entries = list(csv.DictReader(io.StringIO(roster)))
    require(len(entries) == 24, "roster size")
    for r in entries:
        name = r["repository"]
        symbol = r["old"]
        if (not re.fullmatch(r"[A-Za-z0-9.-]+/[A-Za-z0-9_.-]+", name)
                or not re.fullmatch(r"[a-z_][a-z_0-9]*", symbol)):
            raise ValueError("unsupported printed name")
        source = "https://github.com/" + name + "/tree/" + r["revision"]
        project = r"\href{" + source + "}{" + name.replace("_", r"\_") + "}"
        code = r"\texttt{" + symbol.replace("_",r"\_") + "}"
        result.append([project,code,*[r[k] for k in
                                     ("files","unmanaged","selective","smol_gain","qwen_gain")]])
    sums = [sum(int(r[k]) for r in entries)
            for k in ("files","unmanaged","selective","smol_gain","qwen_gain")]
    require(sums[2]-sums[1] == sums[3]+sums[4], "unpaired roster")
    result.append([r"\midrule Total", "", *sums])
    return rows(result)


def create(check=False):
    if not check:
        PAPER.mkdir(exist_ok=True)
    design = verify()
    data = json.loads((EVIDENCE / "summary.json").read_text())
    require(data["freeze"] == key(design), "analysis drift")
    tasks = pool(json.loads((ROOT / "study/sources.json").read_text()))[:design["clusters"]]
    times = index_measurements(tasks)
    windows = window_summary(json.loads((EVIDENCE / "windows.json").read_text()))
    outputs = {PAPER / name: value for name,value in generate(data,times).items()}
    outputs[PAPER / "rotations.tex"] = orders_table()
    outputs[EVIDENCE / "tasks.csv"] = task_table(tasks)
    outputs[PAPER / "packages.tex"] = package_rows(outputs[EVIDENCE / "tasks.csv"])
    outputs[EVIDENCE / "index-summary.json"] = json.dumps(
        dict(index=times,windows=windows),sort_keys=True,indent=2) + "\n"
    for file, text in outputs.items():
        if check:
            require(file.read_text() == text, "stale figure or table " + file.name)
        else:
            file.write_text(text)
        print(file.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify",action="store_true")
    create(parser.parse_args().verify)
