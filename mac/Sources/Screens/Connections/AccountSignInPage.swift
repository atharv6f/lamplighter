// Signing in to an account: what to do, in order, with a button or a field
// under each part. While the sign-in runs the parts give way to a wait, and
// come back as they were filled in when it did not work, since Google and
// GitHub show a secret only once.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page that signs in to an account.
struct AccountSignInPage: View {
    let page: SignInPage
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        let isFirst = page.ended == nil
        AccountFrame(page.head, before: isFirst ? AccountWords.connecting : "", context: context) {
            if isFirst { ConnectTrail(at: 0) }
            if let ended = page.ended, acts.pictured(context) == .asking {
                AccountNotice(ended)
            }
            AccountSignInForm(page: page, acts: acts, context: context) {}
        }
        .onAppear { acts.pageAsks() }
    }
}

/// The two steps of connecting an account, and the one the owner is at.
struct ConnectTrail: View {
    let at: Int

    var body: some View {
        StepTrail([AccountWords.signInStep, AccountWords.chooseStep], at: at)
    }
}

extension ConnectorActs {
    /// Where the sign-in stands, or where a picture's fixture puts it, since
    /// no sign-in runs in a picture.
    func pictured(_ context: ScreenContext) -> ConnectStanding {
        guard case .string(let pictured) = context.local["connections.standing"] else {
            return standing
        }
        return pictured == "waiting" ? .waiting : .failed(.message(RecordText(pictured)))
    }
}

/// What the owner does to sign in, and how the sign-in stands.
struct AccountSignInForm: View {
    let page: SignInPage
    let acts: ConnectorActs
    let context: ScreenContext
    /// The service took the sign-in.
    let signedIn: () -> Void
    @State private var clientId = ""
    @State private var secret = SecretBox()
    @State private var ends: Date

    init(
        page: SignInPage, acts: ConnectorActs, context: ScreenContext,
        signedIn: @escaping () -> Void
    ) {
        self.page = page
        self.acts = acts
        self.context = context
        self.signedIn = signedIn
        _ends = State(initialValue: tokenEnd(from: context.now(), in: context.zone))
    }

    var body: some View {
        let standing = acts.pictured(context)
        let waits = standing == .waiting || standing == .reading
        AccountStandingNotice(standing: standing, acts: acts)
        VStack(alignment: .leading, spacing: 0) {
            if waits {
                AccountWaitCard(standing: standing, page: page, acts: acts, now: context.now)
            }
            // Still there under the wait, with no height: what was typed goes
            // when its field leaves the page.
            parts
                .frame(height: waits ? 0 : nil, alignment: .top)
                .opacity(waits ? 0 : 1)
                .disabled(waits)
                .accessibilityHidden(waits)
        }
        // The service may take the sign-in only at a later "Try again".
        .onChange(of: acts.tookSignIn) { if acts.tookSignIn { signedIn() } }
        MemoryAfter(control: acts.add, zone: context.zone)
        if let foot = page.foot { AccountFoot(foot, icon: .lock) }
    }

    private var parts: some View {
        LinedCard {
            if page.parts.count == 1, let part = page.parts.first {
                HStack(spacing: Space.cards) {
                    SignInPartWords(part: part)
                    control(part.control)
                }
                .padding(Space.cards)
            } else {
                ForEach(page.parts) { part in
                    HStack(alignment: .top, spacing: Space.inCard) {
                        Text(verbatim: "\(part.number)")
                            .textStyle(.heading)
                            .foregroundStyle(Palette.ink3)
                            .frame(width: 20, alignment: .leading)
                        VStack(alignment: .leading, spacing: Space.blocks) {
                            SignInPartWords(part: part)
                            control(part.control)
                        }
                    }
                    .padding(Space.cards)
                }
            }
        }
    }

    @ViewBuilder private func control(_ control: SignInControl) -> some View {
        switch control {
        case .none: EmptyView()
        case .open(let address, let words): OpenPageButton(address: address, words: words)
        case .type(let typed): fields(typed)
        case .signIn(let words):
            Button(action: signIn) { Text(verbatim: words.text) }
                .buttonStyle(.canvas(.ink))
                .disabled(!canSignIn)
        }
    }

    private func fields(_ typed: SignInTyped) -> some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            if typed == .clientId || typed == .clientIdAndSecret {
                NamedField(AccountWords.clientId) {
                    TextField(text: $clientId, prompt: Text(verbatim: "")) {
                        Text(verbatim: AccountWords.clientId.text)
                    }
                    .monoFieldLook()
                    .accessibilityLabel(Text(verbatim: AccountWords.clientId.text))
                }
            }
            if typed == .clientIdAndSecret {
                NamedField(AccountWords.clientSecret) {
                    SecretField(AccountWords.clientSecret, box: secret)
                }
            }
            if typed == .token {
                NamedField(AccountWords.token) {
                    SecretField(AccountWords.token, box: secret)
                }
                NamedField(AccountWords.tokenEnds) {
                    DatePicker(
                        selection: $ends, in: context.now()..., displayedComponents: .date
                    ) { Text(verbatim: AccountWords.tokenEnds.text) }
                    .labelsHidden()
                    .environment(\.timeZone, context.zone.zone)
                    .frame(minHeight: 40)
                }
                .fixedSize()
            }
        }
    }

    /// Whether everything asked for is typed, and an account that is not
    /// added yet can be.
    private var canSignIn: Bool {
        let isFilled =
            switch page.typed {
            case .nothing: true
            case .clientId: !clientId.isEmpty
            case .clientIdAndSecret: !clientId.isEmpty && !secret.isEmpty
            case .token: !secret.isEmpty
            }
        return isFilled && (page.added || context.memoryMaySend(Calls.connectorAdd).sends)
    }

    private var typed: SecretHolder? {
        let id = Array(clientId.utf8)
        return switch page.typed {
        case .nothing: nil
        case .clientId: typedLines([id])
        case .clientIdAndSecret: typedLines([id, secret.lend()])
        case .token: typedLines([secret.lend(), tokenEndLine(ends, in: context.zone)])
        }
    }

    private func signIn() {
        let listed = listedServers(
            context.source.loader.state(Calls.connectorList, ConnectorListParams()))
        Task {
            await acts.connect(page, typed: typed, listed: listed)
            if acts.tookSignIn { signedIn() }
        }
    }
}

/// What one part of signing in is, and how it is done.
private struct SignInPartWords: View {
    let part: SignInPart

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            RecordTextView(part.title, role: .partTitle)
            if let say = part.say { RecordTextView(say, role: .askWhy) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A field under its name.
private struct NamedField<Field: View>: View {
    let name: AppWords
    let field: Field

    init(_ name: AppWords, @ViewBuilder field: () -> Field) {
        self.name = name
        self.field = field()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(name, .label).accessibilityHidden(true)
            field
        }
        // SwiftUI makes the stack an element of its own, with no role, once
        // its name is hidden; as a named group it holds the field.
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Text(verbatim: name.text))
    }
}

/// The button that opens a company's own page in the browser.
struct OpenPageButton: View {
    let address: String
    let words: AppWords
    var height = ButtonHeight.regular
    @Environment(\.webPageOpener) private var opener
    @State private var notOpened = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Button {
                Task { notOpened = await opener?.open(address) == false }
            } label: {
                Text(verbatim: words.text)
                IconView(.openOutside, size: .size14)
            }
            .buttonStyle(.canvas(.line, height: height))
            if notOpened { Phrase(AccountWords.pageNotOpened, .note) }
        }
    }
}

/// The wait for a sign-in: the browser, a token being tried, or the tools
/// being read after either.
struct AccountWaitCard: View {
    let standing: ConnectStanding
    let page: SignInPage?
    let acts: ConnectorActs
    let now: @MainActor () -> Date

    var body: some View {
        LinedCard {
            VStack(spacing: Space.inCard) {
                Spinner(now: now)
                VStack(spacing: Space.inControl) {
                    Phrase(title, .partTitle)
                    if isInBrowser { Phrase(AccountWords.comeBack, .askWhy) }
                }
                .multilineTextAlignment(.center)
                if standing == .waiting {
                    Button {
                        Task { await acts.signIn.stopWaiting() }
                    } label: {
                        Text(verbatim: AccountWords.stop.text)
                    }
                    .buttonStyle(.canvas(.line))
                }
            }
            .frame(maxWidth: .infinity)
            .padding(Space.parts)
        }
    }

    private var isInBrowser: Bool { standing == .waiting && page?.typed != .token }

    private var title: AppWords {
        if standing == .reading { return AccountWords.readingTools }
        return isInBrowser ? AccountWords.finishInBrowser : AccountWords.tryingToken
    }
}

/// A sign-in that ended without the account working: what happened, in the
/// words of what refused it, and what to press.
struct AccountStandingNotice: View {
    let standing: ConnectStanding
    let acts: ConnectorActs

    var body: some View {
        switch standing {
        case .asking, .waiting, .reading:
            EmptyView()
        case .failed(let saying):
            AccountNotice(AccountWords.notSignedIn) { StepSayingView(saying: saying) }
        case .notWorking(let words):
            AccountNotice(AccountWords.noAnswer) {
                MarkedTextView(words, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
            }
        case .notTold:
            AccountNotice(AccountWords.notTold) {
                EmptyView()
            } action: {
                ActButton(
                    AccountWords.tryAgain, kind: .line, height: .small,
                    state: acts.signIn.telling?.act.state.isAtAnEnd == false ? .sending : .ready
                ) { Task { await acts.signIn.telling?.tellNow() } }
            }
        }
    }
}
