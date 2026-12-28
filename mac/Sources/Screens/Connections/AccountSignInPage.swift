// Signing in to an account: what to do, in order, with a button or a field
// under each part. While the sign-in runs the parts give way to a wait, and
// come back as they were filled in when it did not work, since Google and
// GitHub show a secret only once.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page that signs in to an account that is there.
struct AccountSignInPage: View {
    let head: AccountHead
    let page: SignInPage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var disconnecting = false

    var body: some View {
        AccountFrame(context: context) {
            AccountHeading(head: head)
        } action: {
            DisconnectButton(isAsked: $disconnecting, context: context)
        } content: {
            MemoryAfter(control: acts.remove, zone: context.zone)
            if let ended = page.ended, acts.signIn.pictured(context) == .asking {
                AccountNotice(ended)
            }
            AccountSignInForm(page: page, signIn: acts.signIn, context: context) {
                await acts.connect(typed: $0, listed: context.listedAccountIds)
            }
        }
        .asksToDisconnect(
            head, kept: page.kept, isAsked: $disconnecting, acts: acts, context: context
        )
        .onAppear { acts.signIn.pageAsks() }
    }
}

extension ScreenContext {
    /// The ids a sign-in's command may be given.
    @MainActor var listedAccountIds: [String] {
        listedServers(source.loader.state(Calls.connectorList, ConnectorListParams()))
    }
}

extension AccountSignIn {
    /// Where the sign-in stands, or where a picture's fixture puts it, since
    /// no sign-in runs in a picture.
    func pictured(_ context: ScreenContext) -> SignInStanding {
        guard case .string(let pictured) = context.local["connections.standing"] else {
            return standing
        }
        return pictured == "waiting" ? .waiting : .failed(.message(RecordText(pictured)))
    }
}

/// What the owner does to sign in, and how the sign-in stands.
struct AccountSignInForm: View {
    let page: SignInPage
    let signIn: AccountSignIn
    /// Whether the sign-in's button can be pressed at all.
    var maySend = true
    let context: ScreenContext
    /// Signs in, with what was typed.
    let press: (SecretHolder?) async -> Void
    @State private var clientId = ""
    @State private var secret = SecretBox()

    var body: some View {
        let standing = signIn.pictured(context)
        let waits = standing == .waiting || standing == .reading
        AccountStandingNotice(standing: standing, signIn: signIn)
        VStack(alignment: .leading, spacing: 0) {
            if waits {
                AccountWaitCard(
                    standing: standing, page: page, signIn: signIn, now: context.now)
            }
            // Still there under the wait, with no height: what was typed goes
            // when its field leaves the page.
            parts
                .frame(height: waits ? 0 : nil, alignment: .top)
                .opacity(waits ? 0 : 1)
                .disabled(waits)
                .accessibilityHidden(waits)
        }
        if let foot = page.foot { AccountFoot(foot, icon: .lock) }
    }

    private var parts: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            if let lead = page.lead { Phrase(lead, .lead) }
            if let first = page.first { Phrase(first, .askWhy) }
            card
        }
    }

    private var card: some View {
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
            Button {
                let given = typed
                Task { await press(given) }
            } label: {
                Text(verbatim: words.text)
            }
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
            }
        }
    }

    /// Whether everything asked for is typed.
    private var canSignIn: Bool {
        let isFilled =
            switch page.typed {
            case .nothing: true
            case .clientId: !clientId.isEmpty
            case .clientIdAndSecret: !clientId.isEmpty && !secret.isEmpty
            case .token: !secret.isEmpty
            }
        return isFilled && maySend
    }

    private var typed: SecretHolder? {
        let id = Array(clientId.utf8)
        return switch page.typed {
        case .nothing: nil
        case .clientId: typedLines([id])
        case .clientIdAndSecret: typedLines([id, secret.lend()])
        case .token: typedLines([secret.lend()])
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
    let standing: SignInStanding
    let page: SignInPage
    let signIn: AccountSignIn
    let now: @MainActor () -> Date

    var body: some View {
        LinedCard {
            VStack(spacing: Space.inCard) {
                Spinner(now: now)
                VStack(spacing: Space.inControl) {
                    Phrase(title, .partTitle)
                    if isInBrowser {
                        Phrase(AccountWords.comeBack, .askWhy)
                        if let blocked = page.blocked { Phrase(blocked, .askWhy) }
                    }
                }
                .multilineTextAlignment(.center)
                if standing == .waiting {
                    Button {
                        Task { await signIn.step.stopWaiting() }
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

    private var isInBrowser: Bool { standing == .waiting && page.typed != .token }

    private var title: AppWords {
        if standing == .reading { return AccountWords.readingTools }
        return isInBrowser ? AccountWords.finishInBrowser : AccountWords.tryingToken
    }
}

/// A sign-in that ended without the account working: what happened, in the
/// words of what refused it, and what to press.
struct AccountStandingNotice: View {
    let standing: SignInStanding
    let signIn: AccountSignIn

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
                    state: signIn.step.telling?.act.state.isAtAnEnd == false ? .sending : .ready
                ) { Task { await signIn.step.telling?.tellNow() } }
            }
        }
    }
}
