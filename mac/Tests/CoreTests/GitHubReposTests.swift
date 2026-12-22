// The owner's repositories on GitHub: what a page shows for each answer, the
// search, and the picked ones on the composer's chip.

import LinkRecords
import Testing

@testable import Core

@Test func thePageShowsTheRepositoriesOrWhyThereAreNone() {
    let repos = [madeUpRepo("made-up/site"), madeUpRepo("made-up/notes", private: true)]
    #expect(gitHubRepos(.notAsked) == .loading)
    #expect(gitHubRepos(.loading) == .loading)
    #expect(gitHubRepos(.failed(.noAnswer)) == .failed(.noAnswer))
    #expect(gitHubRepos(repoList(repos)) == .repos(repos))
    #expect(gitHubRepos(repoList([])) == .repos([]))
    #expect(gitHubRepos(repoList([], connected: false)) == .notConnected)
    // With a problem no chat can work in a repository, so connecting GitHub
    // is not offered as the way out.
    let problem = memoryWords("Made-up reason.", source: .harness)
    #expect(gitHubRepos(repoList([], connected: false, problem: problem)) == .problem(problem))
    #expect(gitHubRepos(repoList([], problem: problem)) == .problem(problem))
}

@Test func theSearchFindsPartOfANameInAnyCase() {
    let repos = ["made-up/Site-Tools", "made-up/notes", "fern/site"].map { madeUpRepo($0) }
    func found(_ typed: String) -> [String] { reposNamed(typed, in: repos).map(\.name) }
    #expect(found("") == repos.map(\.name))
    #expect(found("  ") == repos.map(\.name))
    #expect(found("SITE ") == ["made-up/Site-Tools", "fern/site"])
    #expect(found("fern/") == ["fern/site"])
    #expect(found("nothing like it").isEmpty)
}

@Test func theChipNamesOneOrTwoRepositoriesAndCountsTheRest() {
    #expect(pickedRepos([]) == [.words(GitHubReposWords.repository)])
    #expect(pickedRepos(["made-up/site"]) == [.record(RecordText("site"))])
    #expect(pickedRepos(["made-up/site", "fern/notes"]) == [.record(RecordText("site, notes"))])
    #expect(
        pickedRepos(["made-up/site", "fern/notes", "fern/catalogue"])
            == [.record(RecordText("site")), .words(" and 2 more")])
}

@Test func gitHubsOwnPagePassesTheCheckEveryAddressPasses() {
    #expect(checkedWebAddress(gitHubTokensPage)?.host == "github.com")
}
