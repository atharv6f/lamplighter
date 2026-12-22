// Repositories and working copies: each repository's line, the form that
// reads a folder and saves with the mark of the list shown, each copy's
// line and whether a chat may carry on in it, a copy's changed files, and
// a discard that carries the commit shown and the name the owner typed.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

@Test func eachRepositorySaysItsFolderWhereItPushesAndHowItIsJudged() {
    guard
        case .rows(let rows) = reposState(
            .loaded(
                RepoListReturns(
                    repos: [
                        madeUpRepo("site-tools"),
                        madeUpRepo("notes", remote: nil, github: nil, tests: []),
                        madeUpRepo("local", github: nil),
                    ], rev: Rev(rawValue: "r-1"), atPos: 3)))
    else {
        Issue.record("The repositories are listed")
        return
    }
    #expect(
        rows[0].line == [
            .words("In "), .record(RecordText("/Users/made-up/code/site-tools")), .words("."),
            .words(" Pushes to "), .record(RecordText("example/made-up")), .words(" on GitHub."),
            .words(" Judged by "), .record(RecordText("make test", look: .mono)), .words("."),
        ])
    #expect(
        rows[1].line.dropFirst(3)
            == [
                .words(" No remote, so nothing can be pushed or reviewed."),
                .words(" No tests named."),
            ])
    #expect(rows[2].line[3] == .words(" Not on GitHub, so it cannot be reviewed."))
}

@Test func thePushTokensRowSaysWhatTheServiceKnowsOfIt() {
    func listed(_ secrets: [Secret]) -> ReadState<SecretListReturns> {
        .loaded(SecretListReturns(secrets: secrets, rev: Rev(rawValue: "s-1"), atPos: 2))
    }
    #expect(
        pushTokenLine(listed([Secret(name: "github_git", set: true)]))
            == ConnectionsWords.pushTokenKept)
    // Another secret being set says nothing of the push token.
    #expect(
        pushTokenLine(
            listed([Secret(name: "anthropic", set: true), Secret(name: "github_git", set: false)]))
            == ConnectionsWords.pushTokenNotKept)
    #expect(pushTokenLine(listed([])) == ConnectionsWords.pushTokenNotKept)
    #expect(pushTokenLine(nil) == ConnectionsWords.pushTokenNotKnown)
    #expect(pushTokenLine(.loading) == "Loading")
    #expect(pushTokenLine(.failed(.noAnswer)) == ReadWords.couldNotRead)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPickedFolderIsReadAndFillsWhatWasNotTyped()
    async
{
    let rig = ActRig(capabilities: ["link", "repos", "coding"])
    let farEnd = await rig.link.connect()
    let form = RepoForm(editing: nil, loader: rig.link.loader, acts: rig.runner)
    form.name = "my-name"
    async let picked: Void = form.picked("/Users/made-up/code/garden")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("repo.look"))
    #expect(memoryParams(line)["path"] == .string("/Users/made-up/code/garden"))
    await farEnd.write(
        resultLine(callNumber(line), RepoLookReturns(repo: madeUpRepo("garden"), atPos: 3)))
    await picked
    #expect(form.name == "my-name", "what the owner typed is kept")
    #expect(form.remote == "https://example.org/made-up.git")
    #expect(form.testCommand == "make test")
    #expect(form.repo?.path == "/Users/made-up/code/garden")
    #expect(form.repo?.github == "example/made-up")
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEmptyNameIsFilledAndAFolderNotReadSaysSo()
    async
{
    let rig = ActRig(capabilities: ["link", "repos", "coding"])
    let farEnd = await rig.link.connect()
    let form = RepoForm(editing: nil, loader: rig.link.loader, acts: rig.runner)
    async let picked: Void = form.picked("/Users/made-up/code/garden")
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(line), RepoLookReturns(repo: madeUpRepo("garden"), atPos: 3)))
    await picked
    #expect(form.name == "garden")
    #expect(!form.couldNotLook)
    async let again: Void = form.picked("/Users/made-up/elsewhere")
    let second = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(second), kind: "invalid_input", reason: "no_such"))
    await again
    #expect(form.couldNotLook)
    #expect(form.looked == nil)
    #expect(form.repo == nil, "a folder not read is no repository")
    #expect(form.folder == "/Users/made-up/elsewhere")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFormThatCannotBeSavedSaysWhatItLacks() async {
    let rig = ActRig(capabilities: ["link", "repos", "coding"])
    let farEnd = await rig.link.connect()
    let form = RepoForm(editing: nil, loader: rig.link.loader, acts: rig.runner)
    #expect(form.notReadyBecause == "Choose the repository's folder first.")
    async let picked: Void = form.picked("/Users/made-up/code/garden")
    let line = await sentCall(farEnd)
    // A folder whose repository the service gives no name.
    let unnamed = Repo(
        name: "", path: "/Users/made-up/code/garden", defaultBranch: "main", testCommand: [],
        testSeconds: 900)
    await farEnd.write(resultLine(callNumber(line), RepoLookReturns(repo: unnamed, atPos: 3)))
    await picked
    #expect(form.notReadyBecause == "Give it a name to add it.")
    form.name = "garden"
    #expect(form.notReadyBecause == nil, "a form that can be saved needs no reason")
    // A folder that could not be read says so under it, so the save says
    // nothing more.
    async let again: Void = form.picked("/Users/made-up/elsewhere")
    let second = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(second), kind: "invalid_input", reason: "no_such"))
    await again
    #expect(form.couldNotLook)
    #expect(form.notReadyBecause == nil)
}

@MainActor @Test func theFormsRepositoryKeepsGitHubOnlyWithTheRemoteItCameFrom() {
    let rig = ActRig(capabilities: ["link", "repos"])
    let form = RepoForm(editing: "garden", loader: rig.link.loader, acts: rig.runner)
    #expect(form.repo == nil, "no folder, no repository")
    form.start(from: madeUpRepo("garden"))
    form.testCommand = "uv run  pytest -q"
    form.testMinutes = 30
    #expect(form.repo?.testCommand == ["uv", "run", "pytest", "-q"])
    #expect(form.repo?.testSeconds == 1800)
    #expect(form.repo?.github == "example/made-up")
    form.remote = "https://example.org/other.git"
    #expect(form.repo?.github == nil, "a new remote's GitHub name is not known")
    form.name = "renamed"
    #expect(form.repo?.name == "garden", "a repository the owner has keeps its name")
    form.remote = "  "
    #expect(form.repo?.remote == nil)
    form.name = " "
    #expect(form.repo == nil, "no name, no repository")
}

@MainActor @Test(.timeLimit(.minutes(1))) func savingSendsTheRepositoryWithTheMarkOfTheListShown()
    async
{
    let rig = ActRig(capabilities: ["link", "repos"])
    let farEnd = await rig.link.connect()
    let form = RepoForm(editing: "garden", loader: rig.link.loader, acts: rig.runner)
    form.start(from: madeUpRepo("garden"))
    async let saved: Void = form.saveIt(shown: Rev(rawValue: "repos-shown"))
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("repo.save"))
    #expect(memoryParams(line)["rev"] == .string("repos-shown"))
    guard case .object(let repo) = memoryParams(line)["repo"] else {
        Issue.record("The repository is sent")
        return
    }
    #expect(repo["name"] == .string("garden"))
    #expect(repo["test_seconds"] == .int(900))
    await farEnd.write(resultLine(callNumber(line), RepoSaveReturns(atPos: 4)))
    await saved
}

private func copies(_ list: [Copy], holdersKnown: Bool = true, sessions: [Session] = [])
    -> CopiesState
{
    copiesState(
        .loaded(
            CopyListReturns(
                copies: list, holdersKnown: holdersKnown, rev: Rev(rawValue: "w-1"), atPos: 3)),
        sessions: Dictionary(uniqueKeysWithValues: sessions.map { ($0.id, $0) }), now: memoryNow,
        zone: memoryZone)
}

private func rows(_ state: CopiesState) -> [CopyRow] {
    guard case .rows(let rows) = state.list else { return [] }
    return rows
}

@Test func eachCopySaysWhoHoldsItWhenItWasMadeAndHowItIsMarked() {
    let page = copies(
        [
            madeUpCopy("w1", heldBy: "ses-date", made: Time(memoryNow.addingTimeInterval(-3600))),
            madeUpCopy("w2", forReview: true),
            madeUpCopy("w3", made: memoryDaysAgo(6), readOutside: true, isPrivate: true),
            madeUpCopy("w4", state: .discarded),
        ],
        sessions: [madeUpChat("ses-date", "Fix the failing date test")])
    #expect(rows(page).map(\.id.rawValue) == ["w1", "w2", "w3"])
    #expect(
        rows(page)[0].line == [
            .words("In use by the chat "),
            .chat(.named(RecordText("Fix the failing date test"))), .words("."),
            .words(" Made today at 13:15."),
        ])
    #expect(rows(page)[1].line.first == .words("A review's copy. Read only."))
    #expect(
        rows(page)[2].line == [
            .words("No chat is working in it."), .words(" Made on Sunday."),
            .words(" Has read outside text."), .words(" Only a private chat may carry on in it."),
        ])
    #expect(rows(page).map(\.carriesOn) == [false, false, true])
    #expect(rows(page).map(\.onlyPrivate) == [false, false, true])
    #expect(rows(page).map(\.held) == [true, false, false])
}

@Test func untilTheHoldersAreKnownNoCopyIsCarriedOn() {
    let page = copies([madeUpCopy("w1")], holdersKnown: false)
    #expect(!page.holdersKnown)
    #expect(rows(page).first?.carriesOn == false)
    #expect(rows(page).first?.line.first == .words("Whether a chat holds it is not known yet."))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func carryingOnSendsTheFirstMessageAndAPrivateCopyStaysPrivate()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let acts = CopiesActs(acts: rig.runner)
    let row = rows(copies([madeUpCopy("w3", isPrivate: true)]))[0]
    acts.open(row)
    #expect(acts.isPrivate)
    acts.text = "Carry on with the date parser."
    async let sent: Void = acts.send()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.carry_on"))
    #expect(memoryParams(line)["workspace"] == .string("w3"))
    #expect(memoryParams(line)["private"] == .bool(true))
    #expect(memoryParams(line)["text"] == .string("Carry on with the date parser."))
    await farEnd.write(
        resultLine(
            callNumber(line),
            CodeCarryOnReturns(
                session: madeUpChat("ses-new", "Date parser"), message: ItemId(rawValue: "i-1"),
                atPos: 4)))
    await sent
    #expect(acts.carryOn?.result?.session.id == SessionId(rawValue: "ses-new"))
}

@Test func eachChangedFileSaysItsCountsAndWhatItCanDo() {
    let state = copyChangesState(
        .loaded(
            CopyChangesReturns(
                copy: madeUpCopy("w1"), commit: "tip-1",
                files: [
                    ChangedFile(
                        path: "src/dates.py", status: "modified", added: 12, removed: 3,
                        bytes: 900, canRunCode: false, changesHowShown: false),
                    ChangedFile(
                        path: "src/settings.py", status: "modified", added: 4, removed: 0,
                        bytes: 90, canRunCode: false, changesHowShown: false),
                    ChangedFile(
                        path: ".github/workflows/tests.yml", status: "modified", added: 3,
                        removed: 1, bytes: 90, canRunCode: true, changesHowShown: true),
                    ChangedFile(
                        path: "logo.png", status: "added", bytes: 4000, canRunCode: false,
                        changesHowShown: false),
                ], added: 19, removed: 4, text: memoryWords("diff", source: .harness),
                atPos: 3)))
    guard case .change(let change) = state else {
        Issue.record("The change is shown")
        return
    }
    #expect(change.files.map(\.counts) == ["+12  -3", "+4", "+3  -1", "not text"])
    #expect(change.files[2].marks == ["can run code", "changes how GitHub shows it"])
    #expect(change.commit == "tip-1")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func discardingACopyCarriesItsCommitAndTheNameTheOwnerTyped()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let discard = CopyDiscard(copy: WorkspaceId(rawValue: "site-tools-1"), acts: rig.runner)
    let change = CopyChange(
        copy: madeUpCopy("site-tools-1"), commit: "tip-shown", files: [],
        text: memoryWords("diff", source: .harness), problem: nil)
    discard.typed = "site-tools"
    #expect(!discard.nameMatches)
    await discard.discardIt(change)
    #expect(discard.discard?.state == .ready, "a name that differs sends nothing")
    discard.typed = "site-tools-1"
    #expect(discard.nameMatches)
    async let discarded: Void = discard.discardIt(change)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("copy.discard"))
    #expect(memoryParams(line)["workspace"] == .string("site-tools-1"))
    #expect(memoryParams(line)["commit"] == .string("tip-shown"))
    #expect(memoryParams(line)["name_typed"] == .string("site-tools-1"))
    await farEnd.write(resultLine(callNumber(line), CopyDiscardReturns(atPos: 4)))
    await discarded
    #expect(discard.discard?.state == .done)
}
