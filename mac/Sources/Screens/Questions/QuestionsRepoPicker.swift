// The repositories a new chat works in: a chip in the home page's composer,
// and the list of the owner's GitHub repositories it opens, to pick one or
// several from. With GitHub not connected the list is the button that
// connects it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The chip, and the list it opens under it.
struct QuestionsRepoPicker: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start
    @State private var isOpen: Bool

    init(context: ScreenContext) {
        self.context = context
        // A picture can show the list open; the app's own `local` holds none.
        _isOpen = State(
            initialValue: context.local[QuestionsLocalNames.reposOpen] == .bool(true))
    }

    var body: some View {
        if let start {
            Button {
                isOpen.toggle()
            } label: {
                HStack(spacing: Space.related) {
                    IconView(.folder, size: .size14)
                    MemoryLineText(pickedRepos(start.repos), role: .switchLabel)
                }
            }
            .buttonStyle(.chip)
            .disabled(!context.memoryMaySend(Calls.codeStart).sends)
            .overlay(alignment: .topLeading) {
                if isOpen {
                    RepoList(start: start, context: context) { isOpen = false }
                        .fixedSize()
                        // Just under the chip, which is as tall as this.
                        .offset(y: 38)
                }
            }
        }
    }
}

/// The list: a search, the repositories with a tick on each picked, and the
/// way to GitHub's page that changes which there are.
private struct RepoList: View {
    let start: HomeStart
    let context: ScreenContext
    let close: () -> Void

    var body: some View {
        let loader = context.source.loader
        let repos = gitHubRepos(loader.state(Calls.repoList, RepoListParams()))
        PageMenu(width: .wide, close: close) {
            if case .repos(let listed) = repos, !listed.isEmpty {
                RepoChoices(start: start, listed: listed)
            } else {
                NoGitHubRepos(repos: repos, context: context).padding(Space.blocks)
            }
            if case .repos = repos {
                MenuRule()
                ChooseOnGitHub()
            }
        }
        .holdingRepos(in: loader)
        .onChange(of: repos, initial: true) {
            if case .repos(let listed) = repos { start.keepOnly(listed: listed.map(\.name)) }
        }
    }
}

/// The repositories to pick from, and the most a chat can use once there.
private struct RepoChoices: View {
    let start: HomeStart
    let listed: [Repo]

    var body: some View {
        let isFull = start.repos.count >= mostRepos
        RepoSearch(repos: listed) { repo in
            let isPicked = start.repos.contains(repo.name)
            RepoChoice(repo: repo, isPicked: isPicked) { start.pickOrLetGo(repo: repo.name) }
                .disabled(isFull && !isPicked)
        }
        if isFull {
            Phrase(GitHubReposWords.most, .itemDetail).padding(.horizontal, Space.blocks)
        }
    }
}

/// One repository, with a tick in its box while it is picked.
private struct RepoChoice: View {
    let repo: Repo
    let isPicked: Bool
    let press: () -> Void

    var body: some View {
        Button(action: press) {
            HStack(spacing: Space.blocks) {
                box
                RecordTextView(RecordText(repo.name), role: .pairValue)
                    .lineLimit(1)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if repo.private {
                    IconView(.lock, size: .size13)
                        .foregroundStyle(Palette.ink3)
                        .accessibilityLabel(Text(verbatim: GitHubReposWords.isPrivate.text))
                }
            }
            .padding(.horizontal, Space.blocks)
            .frame(height: repoRowHeight)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(isPicked ? .isSelected : [])
    }

    private var box: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.small)
        return
            shape
            .fill(isPicked ? Palette.ink : Palette.bg)
            .overlay(shape.strokeBorder(isPicked ? Palette.ink : Palette.line))
            .overlay {
                if isPicked { IconView(.check, size: .size13).foregroundStyle(Palette.bg) }
            }
            .frame(width: 18, height: 18)
            .accessibilityHidden(true)
    }
}

/// Opens GitHub's page of the token in the browser.
private struct ChooseOnGitHub: View {
    @Environment(\.webPageOpener) private var opener
    @State private var notOpened = false

    var body: some View {
        MenuEntry(GitHubReposWords.choose, icon: .openOutside) {
            Task { notOpened = await opener?.open(gitHubTokensPage) == false }
        }
        if notOpened {
            Phrase(AccountWords.pageNotOpened, .itemDetail).padding(.horizontal, Space.blocks)
        }
    }
}
