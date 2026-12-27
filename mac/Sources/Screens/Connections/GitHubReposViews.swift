// The repositories of the owner's GitHub account where a page shows them:
// what stands in their place when there are none to show, the read of them,
// and the way to GitHub's page that changes which there are.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension View {
    /// Holds the read of the repositories while this view is on screen, and
    /// reads them again when the owner comes back to the app, which may be
    /// from changing them on GitHub.
    func holdingRepos(in loader: ReadLoader) -> some View {
        holdingRead(Calls.repoList, RepoListParams(), in: loader)
            .onReceive(
                NotificationCenter.default.publisher(
                    for: NSApplication.didBecomeActiveNotification)
            ) { _ in
                Task { await loader.tryAgain(Calls.repoList, RepoListParams()) }
            }
    }
}

/// What stands in place of the repositories: that they are being read, why
/// they were not, or that GitHub is not connected, with the button that
/// connects it.
struct NoGitHubRepos: View {
    let repos: GitHubRepos
    let context: ScreenContext

    var body: some View {
        switch repos {
        case .loading:
            Phrase(MemoryWords.loading, .note)
        case .failed:
            MemoryReadFailed(tryAgain: tryAgain)
        case .problem(let problem):
            VStack(alignment: .leading, spacing: Space.related) {
                MarkedTextView(problem, role: .note, outsideLabel: ConnectionsWords.serviceSays)
                TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
            }
        case .notConnected:
            HStack(spacing: Space.inCard) {
                AccountTile(.github)
                Phrase(GitHubReposWords.gitHub, .itemTitle)
                Spacer(minLength: 0)
                if let connect = questionsOpener(
                    .addAccount(service: gitHubService), context: context)
                {
                    Button(action: connect) { Text(verbatim: AccountWords.connect.text) }
                        .buttonStyle(.canvas(.ink, height: .small))
                }
            }
        case .repos:
            Phrase(GitHubReposWords.none, .note)
        }
    }

    private func tryAgain() {
        let loader = context.source.loader
        Task { await loader.tryAgain(Calls.repoList, RepoListParams()) }
    }
}

/// How tall a row of the list to pick from is.
let repoRowHeight: CGFloat = 38

/// A search, and a row for each repository it leaves, inside a menu. Six
/// rows show at once, and with more the next is cut in half, so the list
/// looks as if it goes on.
struct RepoSearch<Row: View>: View {
    let repos: [Repo]
    @ViewBuilder let row: (Repo) -> Row
    @State private var typed = ""
    @FocusState private var isSearching: Bool

    var body: some View {
        let found = reposNamed(typed, in: repos)
        search
        MenuRule()
        if found.isEmpty {
            Phrase(GitHubReposWords.noMatches, .note).padding(Space.blocks)
        } else {
            ScrollView {
                VStack(spacing: 0) { ForEach(found, id: \.name) { row($0) } }
            }
            .frame(height: repoRowHeight * (found.count > 6 ? 6.5 : CGFloat(found.count)))
        }
    }

    private var search: some View {
        HStack(spacing: Space.related) {
            IconView(.search, size: .size14).foregroundStyle(Palette.ink3)
            TextField(text: $typed, prompt: Text(verbatim: "")) {
                Text(verbatim: GitHubReposWords.search.text)
            }
            .textFieldStyle(.plain)
            .textStyle(.body)
            .foregroundStyle(Palette.ink)
            .focused($isSearching)
            .accessibilityLabel(Text(verbatim: GitHubReposWords.search.text))
            .background(alignment: .leading) {
                if typed.isEmpty {
                    Phrase(GitHubReposWords.search, .note).accessibilityHidden(true)
                }
            }
        }
        .padding(.vertical, Space.related)
        .padding(.horizontal, Space.blocks)
        // The menu takes the keyboard as it opens, so Escape reaches it. The
        // search asks for it a moment later.
        .task { isSearching = true }
    }
}

/// The repositories on GitHub's page, with the way to change them there.
struct GitHubReposPart: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let repos = gitHubRepos(loader.state(Calls.repoList, RepoListParams()))
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack {
                Phrase(GitHubReposWords.repositories, .label)
                Spacer(minLength: 0)
                OpenPageButton(
                    address: gitHubTokensPage, words: GitHubReposWords.change, height: .small)
            }
            if case .repos(let listed) = repos, !listed.isEmpty {
                LinedCard { ForEach(listed, id: \.name) { row($0) } }
            } else {
                NoGitHubRepos(repos: repos, context: context)
            }
        }
        .holdingRepos(in: loader)
    }

    private func row(_ repo: Repo) -> some View {
        HStack(spacing: Space.inCard) {
            RecordTextView(RecordText(repo.name), role: .itemTitle)
                .frame(maxWidth: .infinity, alignment: .leading)
            Phrase(
                repo.private ? GitHubReposWords.isPrivate : GitHubReposWords.isPublic, .itemDetail)
        }
        .padding(Space.inCard)
    }
}
