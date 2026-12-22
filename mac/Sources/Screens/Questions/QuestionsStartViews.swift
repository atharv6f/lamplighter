// "Review a pull request", as "MainReview" draws it. A pill under the home
// page's composer chooses it, and it then draws the whole centre of the page:
// a form that needs no message. The owner's repositories on GitHub are read
// while it is drawn.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A pill under the home page's composer that chooses a start of this area.
struct QuestionsStartPill: View {
    let words: AppWords
    let name: String
    @Environment(\.homeStartState) private var start

    var body: some View {
        if let start {
            Button {
                start.choose(name)
            } label: {
                Text(verbatim: words.text)
            }
            .buttonStyle(.pill)
        }
    }
}

/// The title of a start and the line under it, under the lamp.
private struct QuestionsStartTitle: View {
    let title: AppWords
    let lead: AppWords
    let context: ScreenContext

    var body: some View {
        Greeting(title, lamp: context.lamp.light.dot) {
            Text(verbatim: lead.text)
                .textStyle(.reading)
                .foregroundStyle(Palette.ink2)
                .frame(maxWidth: 520)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// "Review a pull request", drawn in the home page's centre while chosen.
struct QuestionsMainReviewPart: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var home

    var body: some View {
        if home?.chosen == QuestionsStartNames.review {
            QuestionsMainReview(context: context)
        }
    }
}

private struct QuestionsMainReview: View {
    let context: ScreenContext
    @State private var review: QuestionsReviewStart

    init(context: ScreenContext) {
        self.context = context
        let review = QuestionsReviewStart(acts: context.acts, navigation: context.navigation)
        // A picture shows the number as typed; the app's own `local` holds none.
        if case .string(let typed) = context.local[QuestionsLocalNames.pullTyped] {
            review.pullTyped = typed
        }
        _review = State(initialValue: review)
    }

    var body: some View {
        VStack(spacing: Space.parts) {
            QuestionsStartTitle(
                title: QuestionsStartWords.review, lead: QuestionsStartWords.reviewLead,
                context: context)
            let repos = gitHubRepos(
                context.source.loader.state(Calls.repoList, RepoListParams()))
            if case .repos(let listed) = repos, let repo = review.repo(in: listed) {
                QuestionsReviewForm(review: review, repo: repo, repos: listed, context: context)
                QuestionsStartAfter(
                    control: review.control?.erased,
                    pressAgain: { Task { await review.start(repos: listed) } },
                    tryAgain: { Task { await review.tryAgain() } },
                    seeWhatWasSaved: { review.control?.seeWhatWasSaved() })
            } else {
                NoGitHubRepos(repos: repos, context: context).frame(maxWidth: 400)
            }
        }
        .holdingRepos(in: context.source.loader)
        .onDisappear { review.control?.leave() }
    }
}

/// The review's form: the repository, the pull request's number, and the
/// branch it is compared with, then the button.
private struct QuestionsReviewForm: View {
    @Bindable var review: QuestionsReviewStart
    let repo: Repo
    let repos: [Repo]
    let context: ScreenContext
    @State private var repoListOpen = false
    @State private var againstOpen = false

    var body: some View {
        let maySend = context.state.maySend(
            Calls.codeReview.row, offered: context.source.store.facts)
        VStack(alignment: .leading, spacing: Space.inControl) {
            RowList {
                ListRow {
                    Text(verbatim: QuestionsStartWords.repository.text)
                } trailing: {
                    repoPick
                }
                ListRow {
                    Text(verbatim: QuestionsStartWords.pullRequest.text)
                } trailing: {
                    TextField(
                        text: $review.pullTyped,
                        prompt: Text(verbatim: QuestionsStartWords.pullNumber.text)
                    ) {
                        Text(verbatim: QuestionsStartWords.pullNumber.text)
                    }
                    .monoFieldLook()
                    .frame(width: 96)
                    .onSubmit(start)
                }
                ListRow {
                    Text(verbatim: QuestionsStartWords.against.text)
                } trailing: {
                    againstPick
                }
            }
            HStack {
                Spacer(minLength: 0)
                ActButton(
                    QuestionsStartWords.startReview, kind: .ink,
                    state: review.control?.state == .sending ? .sending : .ready, action: start
                )
                .disabled(!review.canStart(repos: repos) || !maySend.sends)
            }
            .padding(.top, Space.related)
        }
        .padding(.top, Space.related)
        .padding(.horizontal, Space.cards)
        .padding(.bottom, Space.inCard)
        .background(
            RoundedRectangle(cornerRadius: Radius.card).fill(Palette.bg).dropShadow(.card)
        )
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
    }

    private var repoPick: some View {
        Button {
            repoListOpen.toggle()
        } label: {
            RecordTextView(RecordText(repo.name), role: .pairValue)
        }
        .buttonStyle(.pick)
        .accessibilityLabel(Text(verbatim: QuestionsStartWords.repository.text))
        .overlay(alignment: .topTrailing) {
            if repoListOpen {
                QuestionsRepoList(
                    repos: repos, picked: repo.name,
                    pick: { name in
                        repoListOpen = false
                        review.pickRepo(name)
                    }, close: { repoListOpen = false }
                )
                .fixedSize()
                .offset(y: 42)
            }
        }
        .zIndex(1)
    }

    private var againstPick: some View {
        Button {
            againstOpen.toggle()
        } label: {
            RecordTextView(
                RecordText(review.against ?? repo.defaultBranch, look: .mono), role: .pairValue)
        }
        .buttonStyle(.pick)
        .accessibilityLabel(Text(verbatim: QuestionsStartWords.against.text))
        .overlay(alignment: .topTrailing) {
            if againstOpen {
                QuestionsBranchList(
                    heading: QuestionsStartWords.compareWith, defaultBranch: repo.defaultBranch,
                    chosen: review.against,
                    pick: { branch in
                        againstOpen = false
                        review.against = branch
                    }, close: { againstOpen = false }
                )
                .fixedSize()
                .offset(y: 42)
            }
        }
        .zIndex(1)
    }

    private func start() {
        Task { await review.start(repos: repos) }
    }
}

/// The list of repositories, the one in use ticked.
private struct QuestionsRepoList: View {
    let repos: [Repo]
    let picked: String
    let pick: (String) -> Void
    let close: () -> Void

    var body: some View {
        PageMenu(width: .wide, close: close) {
            RepoSearch(repos: repos) { repo in
                QuestionsMenuRow(isChosen: repo.name == picked, action: { pick(repo.name) }) {
                    RecordTextView(RecordText(repo.name), role: .pairValue).lineLimit(1)
                }
                .frame(height: repoRowHeight)
            }
        }
    }
}

/// What a review compares the change with: the default
/// branch, or a branch or commit typed in.
private struct QuestionsBranchList: View {
    let heading: AppWords
    let defaultBranch: String
    /// Nil: the default branch.
    let chosen: String?
    let pick: (String?) -> Void
    let close: () -> Void
    @State private var typed = ""

    var body: some View {
        PageMenu(width: .wide, close: close) {
            MenuHeading(heading)
            QuestionsMenuRow(isChosen: chosen == nil, action: { pick(nil) }) {
                HStack(spacing: Space.related) {
                    Text(verbatim: QuestionsStartWords.defaultBranch.text)
                    RecordTextView(RecordText(defaultBranch, look: .mono), role: .pairValue)
                }
            }
            MenuRule()
            HStack(spacing: Space.related) {
                TextField(
                    text: $typed,
                    prompt: Text(verbatim: QuestionsStartWords.branchOrCommit.text)
                ) {
                    Text(verbatim: QuestionsStartWords.branchOrCommit.text)
                }
                .monoFieldLook()
                .onSubmit(useTyped)
                Button(action: useTyped) { Text(verbatim: QuestionsStartWords.use.text) }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .padding(.horizontal, Space.blocks)
            .padding(.vertical, Space.related)
        }
        .onAppear { typed = chosen ?? "" }
    }

    private func useTyped() {
        let branch = typed.trimmingCharacters(in: .whitespaces)
        guard !branch.isEmpty else { return }
        pick(branch == defaultBranch ? nil : branch)
    }
}

/// A row of a menu that names a record's text: what it shows, and a tick
/// when it is the one chosen. The design's menu entry draws only the app's
/// own words.
private struct QuestionsMenuRow<Label: View>: View {
    let isChosen: Bool
    let action: () -> Void
    @ViewBuilder let label: Label

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                label.frame(maxWidth: .infinity, alignment: .leading)
                if isChosen {
                    IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                }
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }
}

/// Under a start, once it is past its press: the lines after the act with
/// the presses they offer. No start of this area asks for a confirmation.
private struct QuestionsStartAfter: View {
    let control: (state: ActState, canTryAgain: Bool, proofNotPossible: Bool)?
    let pressAgain: () -> Void
    let tryAgain: () -> Void
    let seeWhatWasSaved: () -> Void

    var body: some View {
        if let control,
            let after = startAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .pressAgain: pressAgain()
                case .tryAgain: tryAgain()
                case .seeWhatWasSaved: seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }
}

extension ActControl {
    /// What the lines after an act read from it.
    fileprivate var erased: (state: ActState, canTryAgain: Bool, proofNotPossible: Bool) {
        (state, canTryAgain, proofNotPossible)
    }
}
