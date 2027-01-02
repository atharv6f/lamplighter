// The page frames: what sits right of the side menu. A chat's page has its
// head, its talk and the composer at the foot. A place's page has its title,
// perhaps a way back, an action and a lead line, then its lists, perhaps a
// foot that stays in view, with room for a panel at the right. A plain page is
// only its content. The home page centres its greeting and composer. The
// settings' pages are place pages beside the settings' menu, so they need no
// frame of their own.

import SwiftUI
import Words

/// How wide a page's column of content may grow.
public enum PageWidth: CGFloat, Sendable {
    /// The column of nearly every page.
    case regular = 720
    /// The settings' column. A row's name and its control stand at the two
    /// ends of it, and wider apart the eye loses the row.
    case settings = 640
    /// The chat's column, for the talk and the message box under it.
    case reading = 760
    /// A wider column, for a page that sets a table side by side.
    case wide = 820
    /// The column of a page of pictures, three to a row.
    case pictures = 960
    /// The widest column, for a board that sets its columns side by side.
    case board = 1120

    /// The room between the page's parts. The settings' groups are lists with
    /// no ground of their own, so they stand closer than other pages' parts.
    var betweenParts: CGFloat { self == .settings ? Space.cards : Space.page }
    /// The room above the page's title.
    var aboveTitle: CGFloat { self == .settings ? Space.page : Space.page + Space.cards }
}

/// A page outside the chat with only its content: the frame's room and
/// width, and nothing else.
public struct PlainPage<Content: View>: View {
    let width: PageWidth
    let content: Content

    /// The page, with its parts one under another.
    public init(width: PageWidth = .regular, @ViewBuilder content: () -> Content) {
        self.width = width
        self.content = content()
    }

    /// The column, centred, on the page's white.
    public var body: some View {
        PageColumn(width: width) { content }
            .background(Palette.bg)
    }
}

/// The foot of a page that has none of its own, handed down from outside it.
/// `id` tells one page's from another's, so what was typed on one is not
/// carried to the next.
public struct PageFoot {
    let id: AnyHashable
    let view: AnyView

    /// The foot of the page named.
    public init(id: AnyHashable, @ViewBuilder view: () -> some View) {
        self.id = id
        self.view = AnyView(view())
    }
}

extension EnvironmentValues {
    /// The foot of the page shown, for a page that has none of its own.
    @Entry public var pageFoot: PageFoot? = nil
}

/// A page outside the chat, in the canvas's fixed order: perhaps the way
/// back, the title with at most one action, perhaps a lead line, then the
/// page's lists. A foot may stay in view under them, and a panel may stand at
/// its right.
public struct PlacePage<
    Title: View, Back: View, Action: View, Lead: View, Content: View, Panel: View, Foot: View
>: View {
    let title: Title
    let width: PageWidth
    let back: Back
    let action: Action
    let lead: Lead
    let content: Content
    let panel: Panel
    let foot: Foot
    @Environment(\.pageFoot) private var pageFoot

    /// The page, with a title that is a record's text: the view draws it in
    /// the role `pageTitle`. Any of the way back, the action, the lead line,
    /// the panel and the foot may be left out.
    public init(
        @ViewBuilder title: () -> Title,
        width: PageWidth = .regular,
        @ViewBuilder back: () -> Back = { EmptyView() },
        @ViewBuilder action: () -> Action = { EmptyView() },
        @ViewBuilder lead: () -> Lead = { EmptyView() },
        @ViewBuilder panel: () -> Panel = { EmptyView() },
        @ViewBuilder foot: () -> Foot = { EmptyView() },
        @ViewBuilder content: () -> Content
    ) {
        self.title = title()
        self.width = width
        self.back = back()
        self.action = action()
        self.lead = lead()
        self.content = content()
        self.panel = panel()
        self.foot = foot()
    }

    /// The column over the foot, then the panel.
    public var body: some View {
        HStack(alignment: .top, spacing: 0) {
            VStack(spacing: 0) {
                PageColumn(width: width) {
                    VStack(alignment: .leading, spacing: Space.inCard) {
                        back
                        titleRow
                        lead
                    }
                    content
                }
                // Room is given to the foot itself, so none is kept for a
                // foot left out.
                ownFootOrPages
                    .frame(maxWidth: width.rawValue)
                    .frame(maxWidth: .infinity)
                    .padding(.top, Space.blocks)
                    .padding(.horizontal, Space.parts)
                    .padding(.bottom, Space.cards)
                    .overlay(alignment: .top) { FadeOverTheFoot() }
            }
            // For a control in the foot, whose menu goes up over the column.
            .drawsOpenMenu()
            panel
        }
        .background(Palette.bg)
    }

    /// The page's own foot, or the one handed down to it.
    @ViewBuilder private var ownFootOrPages: some View {
        if Foot.self != EmptyView.self {
            foot
        } else if let pageFoot {
            pageFoot.view.id(pageFoot.id)
        }
    }

    /// The title with the action at the right, or under it when both do not
    /// fit on one line, as the canvas's wrapping row does.
    private var titleRow: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Space.inCard) {
                heading
                Spacer(minLength: 0)
                action
            }
            VStack(alignment: .leading, spacing: Space.inCard) {
                heading
                action
            }
        }
    }

    private var heading: some View {
        title.accessibilityAddTraits(.isHeader)
    }
}

extension PlacePage where Title == PageTitle {
    /// The page, titled with the app's own words. Any of the way back, the
    /// action, the lead line, the panel and the foot may be left out.
    public init(
        _ title: AppWords,
        width: PageWidth = .regular,
        @ViewBuilder back: () -> Back = { EmptyView() },
        @ViewBuilder action: () -> Action = { EmptyView() },
        @ViewBuilder lead: () -> Lead = { EmptyView() },
        @ViewBuilder panel: () -> Panel = { EmptyView() },
        @ViewBuilder foot: () -> Foot = { EmptyView() },
        @ViewBuilder content: () -> Content
    ) {
        self.init(
            title: { PageTitle(title) }, width: width, back: back, action: action, lead: lead,
            panel: panel, foot: foot, content: content)
    }
}

/// Fades out the lines that run on behind a page's foot, just above it. Cut
/// off straight, a line there reads as broken, and a card as a part of the
/// foot.
private struct FadeOverTheFoot: View {
    var body: some View {
        LinearGradient(
            colors: [Palette.bg.opacity(0), Palette.bg], startPoint: .top, endPoint: .bottom
        )
        .frame(height: Space.parts)
        .offset(y: -Space.parts)
        // What it fades can still be pressed.
        .allowsHitTesting(false)
    }
}

/// A page's title in the app's own words.
public struct PageTitle: View {
    let words: AppWords

    /// The title.
    public init(_ words: AppWords) {
        self.words = words
    }

    /// The words in the page title's style.
    public var body: some View {
        Text(verbatim: words.text)
            .textStyle(.pageTitle)
            .foregroundStyle(Palette.ink)
    }
}

/// The column every page outside the chat shares: centred, no wider than its
/// width, with the canvas's room above and below, scrolling when it is long.
private struct PageColumn<Content: View>: View {
    let width: PageWidth
    let content: Content

    init(width: PageWidth, @ViewBuilder content: () -> Content) {
        self.width = width
        self.content = content()
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: width.betweenParts) { content }
                .frame(maxWidth: width.rawValue, alignment: .leading)
                .frame(maxWidth: .infinity)
                .padding(.top, width.aboveTitle)
                .padding(.horizontal, Space.parts)
                .padding(.bottom, Space.page + Space.parts)
                .drawsOpenMenu()
        }
    }
}

/// A chat's page: perhaps a band across the top, then the chat's head, its
/// talk, and the composer at the foot, with room for a panel at the right.
public struct ChatPage<
    Title: View, Note: View, Controls: View, Banner: View, Talk: View, Above: View,
    ComposerPart: View, Panel: View
>: View {
    let title: Title
    let note: Note
    let controls: Controls
    let banner: Banner
    let talk: Talk
    let above: Above
    let composer: ComposerPart
    let panel: Panel
    let scroll: ScrollViewProxy?
    let toEnd: Int
    let follows: Bool
    let toEndWords: AppWords
    let columnWidth: CGFloat?
    let showsChat: Bool
    /// The height the page is given, and what the band takes of it.
    @State private var given: CGFloat? = nil
    @State private var bandHeight: CGFloat = 0
    @Environment(\.ground) private var ground

    /// The page. The title is the chat's name, which the service gave, so
    /// the screen hands it in as a view. The note beside it, the band, what
    /// stands above the composer and the panel may be left out. `toEnd`
    /// counts the times the page is told to go to the talk's end, as for a
    /// message sent from it: at each one it goes there, through `scroll`. The
    /// end also stays in view until the owner scrolls away from it, and then a
    /// round arrow, named by `toEndWords`, goes back there. `follows` is
    /// false while the page shows a part of the talk instead, such as the
    /// part around a search hit. `columnWidth` is the most the chat takes, for a
    /// panel that is to have the rest; with none, the chat has all that the
    /// panel leaves. `showsChat` is false while the panel has the whole page.
    public init(
        scroll: ScrollViewProxy? = nil,
        toEnd: Int = 0,
        follows: Bool = true,
        toEndWords: AppWords,
        columnWidth: CGFloat? = nil,
        showsChat: Bool = true,
        @ViewBuilder title: () -> Title,
        @ViewBuilder note: () -> Note = { EmptyView() },
        @ViewBuilder controls: () -> Controls,
        @ViewBuilder banner: () -> Banner = { EmptyView() },
        @ViewBuilder talk: () -> Talk,
        @ViewBuilder above: () -> Above = { EmptyView() },
        @ViewBuilder composer: () -> ComposerPart,
        @ViewBuilder panel: () -> Panel = { EmptyView() }
    ) {
        self.title = title()
        self.note = note()
        self.controls = controls()
        self.banner = banner()
        self.talk = talk()
        self.above = above()
        self.composer = composer()
        self.panel = panel()
        self.scroll = scroll
        self.toEnd = toEnd
        self.follows = follows
        self.toEndWords = toEndWords
        self.columnWidth = columnWidth
        self.showsChat = showsChat
    }

    /// The band, then the chat's column beside the panel.
    public var body: some View {
        KeepsToItsHeight(least: leastHeight) {
            ZStack(alignment: .top) {
                // As tall as the page is given, also when its parts take more.
                Color.clear.onGeometryChange(for: CGFloat.self) {
                    $0.size.height
                } action: {
                    given = $0
                }
                // Until the height is known the foot takes the least it can.
                parts.environment(\.mostChatFoot, (given ?? 0) - bandHeight - headHeight)
            }
        }
        .background(ground == .night ? Palette.night : Palette.bg)
    }

    private var parts: some View {
        VStack(spacing: 0) {
            banner.onGeometryChange(for: CGFloat.self) {
                $0.size.height
            } action: {
                bandHeight = $0
            }
            GivesWayRow {
                if showsChat { chatColumn }
                panel
            }
        }
    }

    private var chatColumn: some View {
        VStack(spacing: 0) {
            // Above the talk, so a menu opened from the head's
            // controls is drawn over the rows rather than under them.
            head.zIndex(1)
            talkColumn
            composerColumn
        }
        // Around all three, since the talk cuts off what it draws at the
        // message box's edge: there a menu lay behind the box.
        .drawsOpenMenu()
        .frame(maxWidth: columnWidth)
    }

    private var head: some View {
        HStack(spacing: Space.inCard) {
            title
                .textStyle(.body.semibold)
                .foregroundStyle(ground == .night ? Palette.ntext : Palette.ink)
                .lineLimit(1)
            // A long title gives way, so the page is never wider than its
            // window. The note and the controls keep their width.
            note
                .textStyle(.body)
                .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
                .lineLimit(1)
                .layoutPriority(1)
            Spacer(minLength: 0)
            controls.layoutPriority(1)
        }
        .frame(minHeight: 30)
        .padding(.top, Space.inCard)
        .padding(.leading, Space.parts)
        .padding(.trailing, Space.cards)
        .padding(.bottom, Space.related)
    }

    /// The talk scrolls, and a long one opens at its newest part, at the foot. This
    /// stack makes all it holds, not only what is near the window: a lazy
    /// stack held at the foot never settled once a reply came under the
    /// newest message, and laid the page out again on every turn of the main
    /// loop. The screen hands in a long talk's older rows in a lazy stack of
    /// their own, above the newest.
    private var talkColumn: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Space.cards) { talk }
                .id(WholeTalk())
                .frame(maxWidth: PageWidth.reading.rawValue, alignment: .leading)
                .frame(maxWidth: .infinity)
                .padding(.top, Space.cards)
                .padding(.horizontal, Space.parts)
        }
        .defaultScrollAnchor(.bottom, for: .initialOffset)
        .defaultScrollAnchor(.bottom, for: .sizeChanges)
        // A talk shorter than its room starts under the head, as designed. At
        // the foot it stood far from the top, where the owner begins to read.
        .defaultScrollAnchor(.top, for: .alignment)
        .modifier(
            HeldAtItsEnd(
                scroll: scroll, toEnd: toEnd, mayFollow: follows, toEndWords: toEndWords))
    }

    private var composerColumn: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            above
            composer
        }
        .frame(maxWidth: PageWidth.reading.rawValue)
        .frame(maxWidth: .infinity)
        .padding(.top, roomUnderTheTalk)
        .padding(.horizontal, Space.parts)
        .padding(.bottom, Space.cards)
        .coordinateSpace(.chatFoot)
    }
}

/// The most a chat's page asks its window for, however much it needs. It holds a
/// question's title, who gets what it sends, and its answers on two rows. The page
/// of a chat that asks nothing needs less, and asks for less.
private let leastHeight: CGFloat = 640

/// Takes the height it is offered, even when what it holds needs more, which then
/// runs out at the foot. SwiftUI makes a window as tall as its content needs, so a
/// card that was tall for a moment made the window grow, and with the new room the
/// card stayed tall.
private struct KeepsToItsHeight: Layout {
    let least: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        guard let part = subviews.first else { return .zero }
        let needed = part.sizeThatFits(proposal)
        guard let offered = proposal.height else { return needed }
        return CGSize(width: needed.width, height: min(needed.height, max(offered, least)))
    }

    func placeSubviews(
        in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) {
        subviews.first?.place(
            at: bounds.origin, anchor: .topLeading, proposal: ProposedViewSize(bounds.size))
    }
}

/// The head of a chat's page, and a sliver of the talk under it.
private let headHeight: CGFloat = 64

extension EnvironmentValues {
    /// The most height the foot of a chat's page can take: the message box and
    /// what stands over it. Nil outside such a page.
    @Entry public var mostChatFoot: CGFloat? = nil
}

extension CoordinateSpaceProtocol where Self == NamedCoordinateSpace {
    /// The foot of a chat's page: the message box and what stands over it.
    public static var chatFoot: Self { .named("chatFoot") }
}

/// How far the composer stands under the talk.
private let roomUnderTheTalk = Space.parts

/// Names the whole talk, so the page can scroll to its foot.
private struct WholeTalk: Hashable {}

/// Keeps the talk's end in view until the owner scrolls away from it, and
/// then shows the way back. The scroll view's own anchor holds the end while
/// rows come in, but not when a line comes under the composer and makes the
/// talk's window shorter, nor when rows come in while others are still
/// moving: the end is then below the window.
private struct HeldAtItsEnd: ViewModifier {
    let scroll: ScrollViewProxy?
    let toEnd: Int
    let mayFollow: Bool
    let toEndWords: AppWords
    /// Whether the owner is at the end. Only their own scroll, or the page
    /// being told to go there, changes it. Where the page stands does not
    /// tell: a change of height moves the end out of view with no hand on the
    /// page.
    @State private var ownerIsAtTheEnd = true
    /// Whether more than a line or so of the talk is below the window.
    @State private var endIsFarBelow = false
    /// The last look at the end, taken once no height changes any more.
    @State private var lastLook: Task<Void, Never>?

    func body(content: Content) -> some View {
        content
            // The heights alone are watched, not the place: going to the end
            // changes the place, and would call for itself again.
            .onScrollGeometryChange(for: TalkHeights.self) {
                TalkHeights($0)
            } action: { _, _ in
                follow()
                followOnceStill()
            }
            .onScrollPhaseChange { before, now, page in
                if now.isTheOwners {
                    // Nothing pulls the page from under the owner's hand.
                    ownerIsAtTheEnd = false
                } else if before.isTheOwners {
                    ownerIsAtTheEnd = page.geometry.showsTheEnd
                }
            }
            .onChange(of: mayFollow) { follow() }
            .onScrollGeometryChange(for: Bool.self) {
                $0.endIsFarBelow
            } action: { _, isFar in
                endIsFarBelow = isFar
            }
            .onChange(of: toEnd) { bringTheOwnerToTheEnd() }
            .overlay(alignment: .bottom) {
                // While the page follows, the end is far below for a moment
                // each time a row comes in. That is no reason to show it.
                // It stands in the room above the composer, so that it hides
                // none of the words.
                if mayFollow, !ownerIsAtTheEnd, endIsFarBelow {
                    ToEndButton(toEndWords, action: bringTheOwnerToTheEnd)
                        .offset(y: roomUnderTheTalk - Space.inControl)
                }
            }
    }

    private func bringTheOwnerToTheEnd() {
        ownerIsAtTheEnd = true
        goToEnd()
    }

    private func follow() {
        if mayFollow, ownerIsAtTheEnd { goToEnd() }
    }

    /// Follows again after the last change of height. On macOS 27, a scroll
    /// that comes while the page is still moving can stop the move where it
    /// is and then not go anywhere itself, so the end stays below the window.
    /// The wait is longer than the page takes to move.
    private func followOnceStill() {
        lastLook?.cancel()
        lastLook = Task {
            guard (try? await Task.sleep(for: .milliseconds(400))) != nil else { return }
            follow()
        }
    }

    /// Goes once this update is over. A message just sent is laid out by
    /// then, and a scroll the screen makes in the same update, to the row
    /// that was first before older ones came in, is over: two scrolls in one
    /// update add up to a place that is neither. By then the owner may have
    /// begun to scroll, and is left alone.
    private func goToEnd() {
        Task {
            guard ownerIsAtTheEnd else { return }
            scroll?.scrollTo(WholeTalk(), anchor: .bottom)
        }
    }
}

/// The height of the talk and of the window it is seen through.
private struct TalkHeights: Equatable {
    let talk: CGFloat
    let window: CGFloat

    init(_ page: ScrollGeometry) {
        talk = page.contentSize.height
        window = page.containerSize.height
    }
}

extension ScrollGeometry {
    /// Within a point, since a window's sizes are rounded to pixels.
    fileprivate var showsTheEnd: Bool { visibleRect.maxY >= contentSize.height - 1 }
    /// Too far to be a small slip of the hand.
    fileprivate var endIsFarBelow: Bool { visibleRect.maxY < contentSize.height - 40 }
}

extension ScrollPhase {
    /// Whether the owner's hand moves the page, or the push it gave does. A
    /// wheel, the scroll bar and Page Up all count as a hand.
    fileprivate var isTheOwners: Bool {
        self == .tracking || self == .interacting || self == .decelerating
    }
}

/// The home page's frame: perhaps a band across the top, then its parts
/// centred in the page, the greeting, the composer and the ways in.
public struct HomeCentre<Banner: View, Content: View>: View {
    let banner: Banner
    let content: Content

    /// The frame, with its parts one under another.
    public init(
        @ViewBuilder banner: () -> Banner = { EmptyView() },
        @ViewBuilder content: () -> Content
    ) {
        self.banner = banner()
        self.content = content()
    }

    /// The band, then the parts in the middle of what is left. When they
    /// are taller than the window, such as with a card under the composer,
    /// the page scrolls rather than cut the card off.
    public var body: some View {
        VStack(spacing: 0) {
            banner
            GeometryReader { room in
                ScrollView {
                    VStack(spacing: Space.parts) { content }
                        .frame(maxWidth: PageWidth.regular.rawValue)
                        .padding(.bottom, Space.page + Space.parts)
                        .padding(.vertical, Space.parts)
                        .padding(.horizontal, Space.parts)
                        .frame(maxWidth: .infinity, minHeight: room.size.height)
                        .drawsOpenMenu()
                }
                .scrollBounceBehavior(.basedOnSize)
            }
        }
        .background(Palette.bg)
    }
}

/// The home page's greeting: the lamp, the greeting, and the lines under it.
public struct Greeting<Lines: View>: View {
    let lamp: DotKind
    let words: AppWords
    let lines: Lines

    /// The greeting, under the lamp in the service's state, with the lines
    /// the screen hands in.
    public init(_ words: AppWords, lamp: DotKind, @ViewBuilder lines: () -> Lines) {
        self.lamp = lamp
        self.words = words
        self.lines = lines()
    }

    /// All three centred. The lamp is hidden from VoiceOver, since a line
    /// under the greeting says the state.
    public var body: some View {
        VStack(spacing: Space.inCard) {
            Dot(lamp, size: .size12).accessibilityHidden(true)
            Text(verbatim: words.text)
                .textStyle(.greeting)
                .foregroundStyle(Palette.ink)
                .accessibilityAddTraits(.isHeader)
            VStack(spacing: Space.related) { lines }
        }
        .multilineTextAlignment(.center)
    }
}
