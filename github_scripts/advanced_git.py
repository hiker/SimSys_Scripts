##############################################################################
# (c) Crown copyright Met Office. All rights reserved.
# For further details please refer to the file COPYRIGHT
# which you should have received as part of this distribution
##############################################################################
"""
An advanced git tool
"""

from datetime import datetime
import re
import logging
from pathlib import Path
from shutil import rmtree
from typing import Union

from .fab.tools.rsync import Rsync
from .fab.tools.versioning import Git


logger = logging.getLogger(__name__)


def datetime_str() -> str:
    """
    Create and return a datetime string at the current time
    """
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class AdvancedGit(Git):
    """
    This class provides high-level git functionality. It uses Fab's
    Git tool as base class to execute all git commands.
    """

    @staticmethod
    def check_existing(loc: Path) -> None:
        """
        If the repository exists and isn't a git repo, exit now as we do not
        want to overwrite it.

        :param loc: The path to check.
        """

        if loc.exists():
            if not Path(loc / ".git").exists():
                raise FileExistsError(
                    f"The destination, '{loc}', already exists but isn't a "
                    f"git directory. Exiting so as to not overwrite it."
                )

    @staticmethod
    def determine_mirror_fetch(repo_source: str, repo_ref: str) -> str:
        """
        Determine the fetch ref for the git mirrors
        """

        repo_source = repo_source.removeprefix("git@github.com:")
        repo_source = repo_source.removeprefix("https://github.com/")
        user = repo_source.split("/")[0]
        # Check that the user is different to the Upstream User
        if "MetOffice" in user:
            user = None

        # If the ref is a hash then we don't need the fork user as part of the
        # fetch. Equally, if the user is the Upstream User, it's not needed
        if not user or re.match(r"^\s*([0-9a-f]{40})\s*$", repo_ref):
            fetch = repo_ref
        else:
            fetch = f"{user}/{repo_ref}"

        return fetch

    def sync_repo(self, repo_source: Union[str, Path], repo_ref: str,
                  loc: Path) -> None:
        """
        Rsync a local git clone and checkout the provided ref
        """

        repo_source = str(repo_source)

        # Remove if this clone already exists
        if loc.exists():
            rmtree(loc)

        # Create a clean clone location
        loc.mkdir(parents=True)

        exclude_dirs = []
        try:
            host, path = repo_source.split(":", 1)
            stdout = run_command(f"ssh {host} git -C {path} status "
                                 f"--ignored -s")
        except (NameError, ValueError):
            # In case the path does not contain `host:` - see if it can be
            # accessed locally
            stdout = self.run(f"-C {repo_source} status --ignored -s".split())
        for ignore_file in stdout.split("\n"):
            ignore_file = ignore_file.strip()
            if not ignore_file.startswith("!!"):
                continue
            ignore_file = ignore_file.removeprefix("!!").strip()
            exclude_dirs.append(ignore_file)

        # Trailing slash required for rsync
        rsync = Rsync()
        excludes = ""
        for item in exclude_dirs:
            excludes = f"{excludes} --exclude '{item}'"
        rsync.execute(f"{repo_source}/", loc,
                      excludes.split())

        # Fetch the main branch from origin
        try:
            self.run(f"-C {loc} fetch origin main:main".split())
        except RuntimeError as err:
            # Ignore errors - these are likely because the main branch
            # already exists. Instead write them as warnings.
            logger.warning(
                "Fetching main from origin resulted in an error."
                "This is likely due to the main branch already existing"
                f"\nError message:\n\n{err}"
            )
        if repo_ref:
            self.run(f"-C {loc} checkout {repo_ref}".split())

    def clone_repo(self, repo_source: str, repo_ref: str, loc: Path) -> None:
        """
        Clone the repo and checkout the provided ref
        Only if a remote source

        :param repo_source: ssh url of the source repository
        :param repo_ref: git ref for the source. An empty string will get the
            default branch
        :param loc: path to clone the repository to
        """

        if not loc.exists():
            # Create a clean clone location
            loc.mkdir(parents=True)

            # This process is equivalent to doing a git clone
            # It saves a small amount of space by not fetching all refs
            commands = (
                f"-C {loc} init",
                f"-C {loc} remote add origin {repo_source}",
                f"-C {loc} fetch origin {repo_ref}",
                f"-C {loc} checkout FETCH_HEAD",
                f"-C {loc} fetch origin main:main",
            )
            for command in commands:
                self.run(command.split())
        else:
            self.check_existing(loc)
            commands = (
                f"-C {loc} fetch origin {repo_ref}",
                f"-C {loc} checkout FETCH_HEAD",
            )
            for command in commands:
                self.run(command.split())

    def clone_repo_mirror(
        self,
        repo_source: str,
        repo_ref: str,
        mirror_loc: Path,
        loc: Path,
    ) -> None:
        """
        Clone a repo source using a local git mirror.
        Assume the mirror is set up as per the Met Office
        :param repo_source: ssh url of the source repository
        :param repo_ref: git ref for the source. An empty string will get the
            default branch
        :param mirror_loc: path to the local git mirrors
        :param loc: path to clone the repository to
        """

        if loc.exists():
            self.check_existing(loc)
        # Clone if the repo doesn't exist
        else:
            self.run(['clone', mirror_loc, loc], capture_output=False)

        # If not provided a ref, pull the latest repository and return
        if not repo_ref:
            self.run(['-C', loc, 'pull'])
            return

        fetch = self.determine_mirror_fetch(repo_source, repo_ref)
        self.run(['-C', loc, 'fetch', 'origin', fetch])
        self.run(['-C', loc, 'checkout', 'FETCH_HEAD'])

    def get_source(
        self,
        source: str,
        ref: str,
        dest: Path,
        repo: str,
        use_mirrors: bool = False,
        mirror_loc: Path = Path(""),
    ) -> None:
        """
        Call functions to clone or rsync git source.
        """

        if ".git" in source:
            if use_mirrors:
                logger.info(
                    f"[{datetime_str()}] Cloning {repo} from {mirror_loc} at "
                    f"ref {ref}"
                )
                mirror_repo = repo
                if "jules-internal" in source:
                    mirror_repo = "jules-internal"
                mirror_loc = Path(mirror_loc) / "MetOffice" / mirror_repo
                self.clone_repo_mirror(source, ref, mirror_loc, dest)
            else:
                logger.info(f"[{datetime_str()}] Cloning {repo} from "
                            f"{source} at ref {ref}")
                self.clone_repo(source, ref, dest)
        else:
            logger.info(f"[{datetime_str()}] Syncing {repo} at ref {ref}")
            self.sync_repo(source, ref, dest)

    def get_unmerged(self, loc: Path) -> list[str]:
        """
        Return list of unmerged files in a git clone
        """

        stdout = self.run(f"-C {loc} --no-pager diff --name-only "
                          f"--diff-filter=U".split())
        return stdout.split()

    def handle_merge_conflicts(
            self,
            source: str,
            ref: str,
            loc: Path,
            dependency: str) -> None:
        """
        If merge conflicts are in `rose-stem/` or `dependencies.yaml` then
        accept the current changes and mark as resolved.
        If others remain then raise an error
        """

        # For suites, merge conflicts in these files/directories are
        # unimportant so accept the current changes
        for filepath in ("dependencies.yaml", "rose-stem"):
            full_path = loc / filepath
            if not full_path.exists():
                continue
            logger.warning(f"Ignoring merge conflicts in {filepath}")
            self.run(f"-C {loc} checkout --ours -- {filepath}".split())
            self.run(f"-C {loc} add {filepath}".split())

        # Check if there are any remaining merge conflicts
        unmerged = self.get_unmerged(loc)
        if unmerged:
            files = "\n".join(f for f in unmerged)
            raise RuntimeError(
                f"\nA merge conflict has been identified while merging the "
                f"following branch into the {dependency} source:\n\n"
                f"source: {source}\nref: {ref}\n\n"
                f"with conflicting files:{files}\n\n"
                f"These will need changing in the source branches to be "
                f"useable together"
            )

    def merge_source(
        self,
        source: Union[Path, str],
        ref: str,
        dest: Path,
        repo: str,
        use_mirrors: bool = False,
        mirror_loc: Path = Path(""),
    ) -> None:
        """
        Merge git source into a local git clone. Assumes dest is a git clone
        that this source can be merged into.
        """

        logger.info(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Merging "
            f"{source} at ref {ref} into {repo}"
        )

        if ".git" in str(source):
            if use_mirrors:
                remote_path = Path(mirror_loc) / "MetOffice" / repo
                fetch = self.determine_mirror_fetch(source, ref)
            else:
                remote_path = source
                fetch = ref
        else:
            if not ref:
                raise Exception(
                    f"Cannot merge local source '{source}' with empty ref.\n"
                    "Please enter a valid git ref - if you use a branch, then "
                    "the latest commit to that branch will be used."
                )
            remote_path = source
            fetch = ref

        self.run(f"-C {dest} remote add local {remote_path}".split())
        self.run(f"-C {dest} fetch local {fetch}".split())

        command = f"-C {dest} merge --no-gpg-sign FETCH_HEAD".split()
        try:
            self.run(command)
        except RuntimeError:
            unmerged_files = self.get_unmerged(dest)
            if unmerged_files:
                self.handle_merge_conflicts(source, ref, dest, repo)
            else:
                # Re-raise the exception
                raise

        # Remove the added remote
        self.run(f"-C {dest} remote remove local".split())

    def clone_and_merge(
        self,
        dependency: str,
        opts: Union[list, dict],
        loc: Path,
        use_mirrors: bool,
        mirror_loc: Path,
    ) -> None:
        """
        Wrapper script for calling get_source and merge_source for a single
        dependency

        :params dependency: name of the dependency
        :params opts: dict or list of dicts for a dependency in the
            dependencies file
        :params loc: path to location to clone to
        :params use_mirrors: bool, use local git mirrors if true
        :params mirror_loc: path to local git mirrors
        """

        if not isinstance(opts, list):
            opts = [opts]

        for i, values in enumerate(opts):
            if values["ref"] is None:
                values["ref"] = ""

            # Clone the first provided source
            if i == 0:
                self.get_source(
                    values["source"],
                    values["ref"],
                    loc,
                    dependency,
                    use_mirrors,
                    mirror_loc,
                )
            # For all other sources, attempt to merge into the first
            else:
                self.merge_source(
                    values["source"],
                    values["ref"],
                    loc,
                    dependency,
                    use_mirrors,
                    mirror_loc,
                )
