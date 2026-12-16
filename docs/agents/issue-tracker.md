# Issue tracker: GitHub

Issues and implementation specs live in GitHub Issues for
TheAquaEssence/RSS-Swim-Matching-System. Use the gh CLI.

## Operations

Use --repo TheAquaEssence/RSS-Swim-Matching-System when needed.

- Read: gh issue view <number> --comments
- List: gh issue list --state open --json number,title,body,labels
- Create: gh issue create --title "<title>" --body-file <path>
- Comment: gh issue comment <number> --body-file <path>
- Apply labels: gh issue edit <number> --add-label "<label>"
- Remove labels: gh issue edit <number> --remove-label "<label>"
- Close: gh issue close <number>

Write multiline bodies to a temporary UTF-8 file and pass --body-file.
Follow the repository's public attribution and data-safety rules.

“Publish to the issue tracker” means create a GitHub issue.
“Fetch the relevant ticket” means read the issue and its comments.

## Pull requests as a triage surface

PRs as a request surface: no.
