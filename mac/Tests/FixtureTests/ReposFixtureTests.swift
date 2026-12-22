// The repositories' and working copies' fixtures drawn into their state, as
// the gallery draws them: each held read is one the app can read, and each
// page says what the canvas draws.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func frame(_ screen: String) throws -> ShellFrame {
    try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json")).pictureFrame()
}

@MainActor @Test func theRepositoriesPageReadsItsList() throws {
    let repos = try frame("Repos")
    guard
        case .rows(let repoRows) = reposState(
            repos.source.loader.state(Calls.repoList, RepoListParams()))
    else {
        Issue.record("the repositories are not read")
        return
    }
    #expect(repoRows.map(\.name) == ["site-tools", "notes-scripts"])
}

@MainActor @Test func theFormOpensOnTheFolderItsPictureNames() throws {
    let adding = try frame("RepoAdd")
    #expect(adding.navigation.current == .repoForm(name: nil))
    let form = RepoForm(editing: nil, loader: adding.source.loader, acts: nil)
    guard case .string(let folder) = adding.local["repos.folder"] else {
        Issue.record("the picture names no folder")
        return
    }
    form.filled(from: folder)
    #expect(form.name == "garden-site")
    #expect(form.remote == "https://github.com/example/garden-site.git")
    #expect(form.testCommand == "uv run --frozen pytest -q")
    #expect(form.repo?.defaultBranch == "main")
}

@MainActor @Test func eachPagesPushTokenRowSaysWhatItsSecretListSays() throws {
    let repos = try frame("Repos")
    #expect(repos.source.store.facts?.hello.capabilities.contains("secrets") == true)
    #expect(
        pushTokenLine(repos.source.loader.state(Calls.secretList, SecretListParams()))
            == ConnectionsWords.pushTokenKept)
    let adding = try frame("RepoAdd")
    #expect(
        pushTokenLine(adding.source.loader.state(Calls.secretList, SecretListParams()))
            == ConnectionsWords.pushTokenNotKept)
}

@MainActor @Test func theCopiesAndTheChangeReadTheirLists() throws {
    let copies = try frame("Copies.carrying")
    let state = copiesState(
        copies.source.loader.state(Calls.copyList, CopyListParams()),
        sessions: copies.source.store.sessions, now: copies.now(), zone: copies.zone)
    guard case .rows(let rows) = state.list else {
        Issue.record("the copies are not read")
        return
    }
    #expect(rows.map(\.held) == [true, false, false])
    #expect(rows.map(\.carriesOn) == [false, false, true])
    #expect(copies.local["copies.carrying"] == .string(rows[2].id.rawValue))
    let change = try frame("CopyChanges")
    guard
        case .change(let shown) = copyChangesState(
            change.source.loader.state(
                Calls.copyChanges,
                CopyChangesParams(workspace: WorkspaceId(rawValue: "site-tools-date-fix"))))
    else {
        Issue.record("the change is not read")
        return
    }
    #expect(shown.files.map(\.counts) == ["+12  -3", "+4", "+3  -1"])
    #expect(shown.files.map(\.marks) == [[], [], ["can run code"]])
    #expect(shown.commit == "4f1c2ab")
}
