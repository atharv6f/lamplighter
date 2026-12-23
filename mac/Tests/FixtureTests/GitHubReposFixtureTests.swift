// The fixtures of the owner's repositories on GitHub and of what a chat
// changed in its copy of one, drawn into their state as the gallery draws
// them.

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

@MainActor private func repos(_ screen: String) throws -> GitHubRepos {
    gitHubRepos(try frame(screen).source.loader.state(Calls.repoList, RepoListParams()))
}

private let listed = [
    "sam-example/site-tools", "sam-example/larkspur", "sam-example/notes-scripts",
    "fern-press/catalogue",
]

@MainActor @Test(arguments: ["Main.repos", "Main.reposPicked", "Connector.github", "MainReview"])
func everyPageThatShowsTheRepositoriesShowsTheSameOnes(screen: String) throws {
    guard case .repos(let repos) = try repos(screen) else {
        Issue.record("the repositories are not read")
        return
    }
    #expect(repos.map(\.name) == listed)
    #expect(repos.map(\.private) == [false, true, true, false])
}

@MainActor @Test(arguments: ["Main.reposNoGitHub", "MainReview.noGitHub"])
func withGitHubNotConnectedTheListIsTheWayToConnectIt(screen: String) throws {
    #expect(try repos(screen) == .notConnected)
    #expect(try frame(screen).source.store.facts?.hello.capabilities.contains("coding") == true)
}

@MainActor
@Test(arguments: [
    ("CopyChanges", CopyUse.free(onlyPrivate: false)),
    ("CopyChanges.continuing", .free(onlyPrivate: false)),
    ("CopyChanges.deleting", .free(onlyPrivate: false)),
    ("CopyChanges.held", .held(ConnectionsWords.copyInUse)),
])
func whatAChatChangedIsReadWithWhatMayBeDoneWithIt(screen: String, use: CopyUse) throws {
    let frame = try frame(screen)
    let copy = WorkspaceId(rawValue: "site-tools-date-fix")
    let loader = frame.source.loader
    #expect(copyUse(copy, loader.state(Calls.copyList, CopyListParams())) == use)
    guard
        case .change(let shown) = copyChangesState(
            loader.state(Calls.copyChanges, CopyChangesParams(workspace: copy)))
    else {
        Issue.record("the change is not read")
        return
    }
    #expect(
        copyTitle(shown.copy, frame.source.store.sessions)
            == .chat(.named(RecordText("Fix the failing date test"))))
    #expect(shown.files.map(\.counts) == ["+12  -3", "+4", "+3  -1"])
    #expect(shown.files.map(\.marks) == [[], [], ["can run code"]])
    #expect(shown.commit == "4f1c2ab")
}
