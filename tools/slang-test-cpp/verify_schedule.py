"""Reconstruct resource ownership and case accounting from coordinator events."""
from collections import Counter, defaultdict
import json


class ScheduleAudit:
    def __init__(self, slots, permits):
        self.slots = slots
        self.permits = permits
        self.selected = set()
        self.final = Counter()
        self.device = {}
        self.queued = set()
        self.active = {}
        self.owner = {}
        self.users = defaultdict(set)
        self.max_queue = self.max_active = self.max_devices = 0
        self.groups = self.checks = self.accounted = 0
        self.errors = Counter()
        self.examples = []

    def error(self, reason, event):
        self.errors[reason] += 1
        if len(self.examples) < 20:
            self.examples.append(dict(reason=reason, event=event))

    def observe(self, event):
        kind = event["event"]
        group = event.get("group")
        if kind == "manifest":
            self.device[group] = event["device_group"]
            if not event["retry"]:
                case = event["case"]
                if case in self.selected:
                    self.error("duplicate selection", event)
                self.selected.add(case)
        elif kind == "queued":
            if group in self.queued:
                self.error("group already queued", event)
            self.queued.add(group)
            if len(self.queued) != event["queued"] or len(self.queued) > max(64,8*self.slots):
                self.error("queue depth", event)
            self.max_queue = max(self.max_queue, len(self.queued))
        elif kind == "admitted":
            slot = event["slot"]
            if group not in self.queued or group not in self.device:
                self.error("admitted without queued manifest", event)
            self.queued.discard(group)
            if len(self.queued) != event["queued"]:
                self.error("queue depth", event)
            if not 0 <= slot < self.slots or slot in self.active:
                self.error("slot collision or cap", event)
            keys = set(event["reservations"])
            for key in keys:
                if key in self.owner:
                    self.error("overlapping artifact reservation", event)
                self.owner[key] = (group,slot)
                self.users[key].add(group)
            self.active[slot] = (group,keys)
            devices = sum(self.device.get(g,False) for g,_ in self.active.values())
            if devices != event["device_groups"] or devices > self.permits:
                self.error("device occupancy or cap", event)
            self.max_devices = max(self.max_devices,devices)
            self.max_active = max(self.max_active,len(self.active))
            self.groups += 1
        elif kind == "group_done":
            slot = event["slot"]
            entry = self.active.pop(slot,None)
            if entry is None or entry[0] != group:
                self.error("release without matching admission", event)
            if entry:
                for key in entry[1]:
                    if self.owner.pop(key,None) != (group,slot):
                        self.error("release by different owner", event)
        elif kind == "module_input_verified":
            self.checks += 1
            if event["expected_sha1"] != event["observed_sha1"]:
                self.error("changed module input", event)
        elif kind in ("disposition","cancelled"):
            self.final[event["case"]] += 1
        elif kind == "accounted":
            self.accounted += 1
            if event["selected"] != len(self.selected) or event["final"] != len(self.final):
                self.error("coordinator accounting count mismatch", event)

    def finish(self, ledger):
        if self.queued or self.active or self.owner:
            self.error("unreleased groups or reservations", {})
        if self.accounted != 1:
            self.error("missing or duplicate accounting record", {})
        counts = dict(selected_without_final=len(self.selected-self.final.keys()),
                      unselected_final=len(self.final.keys()-self.selected),
                      duplicate_final=sum(n!=1 for n in self.final.values()),
                      console_only=len(ledger-self.final.keys()),
                      event_only=len(self.final.keys()-ledger))
        for reason,n in counts.items():
            if n:
                self.errors[reason] += n
        return dict(admitted_groups=self.groups, max_queued=self.max_queue,
                    max_active_groups=self.max_active, max_device_groups=self.max_devices,
                    distinct_reserved_paths=len(self.users),
                    paths_reserved_by_multiple_groups=sum(len(g)>1 for g in self.users.values()),
                    verified_module_inputs=self.checks, selected=len(self.selected),
                    final=len(self.final), errors=dict(self.errors), examples=self.examples)


def console_ids(directory):
    with (directory/"cases.jsonl").open(encoding="utf-8") as stream:
        return {json.loads(line)["case"] for line in stream}
