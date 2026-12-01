use crate::plan::Case;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::path::{Component, Path, PathBuf};
use std::sync::{Mutex, MutexGuard};

#[derive(Default)]
pub(crate) struct SharedArtifacts {
    by_file: HashMap<String, Vec<usize>>,
    locks: Vec<Mutex<()>>,
}

fn output_path(value: &str) -> PathBuf {
    let mut path = PathBuf::new();
    for component in Path::new(value).components() {
        match component {
            Component::CurDir => {}
            Component::ParentDir if path.file_name().is_some() => {
                path.pop();
            }
            _ => path.push(component),
        }
    }
    if cfg!(windows) {
        path.as_mut_os_string().make_ascii_lowercase();
    }
    path
}

impl SharedArtifacts {
    pub(crate) fn collect<'a>(cases: impl Iterator<Item = &'a Case>) -> Self {
        let mut owners: BTreeMap<PathBuf, BTreeSet<&str>> = BTreeMap::new();
        for case in cases {
            for args in case.args.windows(2) {
                if matches!(args[0].as_str(), "-o" | "-separate-debug-info-output")
                    && args[1] != "-"
                {
                    owners
                        .entry(output_path(&args[1]))
                        .or_default()
                        .insert(&case.file);
                }
            }
            if let Some((module, unit)) = &case.unit {
                if module == "slang-unit-test-tool"
                    && matches!(
                        unit.as_str(),
                        "replayContextMirrorFileCreation"
                            | "replayContextLoadLatestReplay"
                            | "replayContextFindLatestFolder"
                    )
                {
                    owners
                        .entry(".slang-replays-test".into())
                        .or_default()
                        .insert(&case.file);
                }
            }
        }
        let mut artifacts = Self::default();
        // Every file acquires its locks in the same path order, including files with several outputs.
        for files in owners.into_values().filter(|files| files.len() > 1) {
            let id = artifacts.locks.len();
            artifacts.locks.push(Mutex::new(()));
            for file in files {
                artifacts
                    .by_file
                    .entry(file.to_string())
                    .or_default()
                    .push(id);
            }
        }
        artifacts
    }

    pub(crate) fn acquire(&self, file: &str) -> Vec<MutexGuard<'_, ()>> {
        self.by_file
            .get(file)
            .into_iter()
            .flatten()
            .map(|&id| self.locks[id].lock().unwrap())
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn groups_aliases_and_acquires_shared_outputs_in_consistent_order() {
        let mut a = Case::unit("fixture", "a", 0);
        let mut b = Case::unit("fixture", "b", 0);
        let independent = Case::unit("fixture", "c", 0);
        a.args = ["-o", "out/a", "-o", "out/b"].map(str::to_owned).into();
        b.args = ["-o", "out/b", "-o", "out/dir/../a"]
            .map(str::to_owned)
            .into();
        let locks = SharedArtifacts::collect([&a, &b, &independent].into_iter());
        assert_eq!(locks.by_file[&a.file], locks.by_file[&b.file]);
        let held = locks.acquire(&a.file);
        assert_eq!(held.len(), 2);
        assert!(locks.by_file[&b.file]
            .iter()
            .all(|&id| locks.locks[id].try_lock().is_err()));
        assert!(locks.acquire(&independent.file).is_empty());
        drop(held);
        assert_eq!(locks.acquire(&b.file).len(), 2);
    }

    #[test]
    fn protects_three_replay_units_but_leaves_other_units_available() {
        let cases = [
            "replayContextMirrorFileCreation",
            "replayContextLoadLatestReplay",
            "replayContextFindLatestFolder",
            "utf8Decode",
        ]
        .map(|name| Case::unit("slang-unit-test-tool", name, 0));
        let locks = SharedArtifacts::collect(cases.iter());
        assert_eq!(locks.locks.len(), 1);
        for case in &cases[..3] {
            assert_eq!(locks.by_file[&case.file], [0]);
        }
        assert!(locks.acquire(&cases[3].file).is_empty());
    }
}
