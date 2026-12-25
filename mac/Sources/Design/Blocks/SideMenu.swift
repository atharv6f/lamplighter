// The side menu at the window's left: the name and the service's state at
// the top, then new chat and search, the places, the chats with their
// folders, and settings at the foot. The menu is a frame and its parts. The
// window's shell decides which parts show and what each one opens, since
// that comes from the service's records and the app's routes.

import SwiftUI
import Words

/// The least height of the side menu's chats: their heading and three rows.
let sideMenuChatsLeastHeight: CGFloat = 148

/// How tall the fade at the foot of the side menu's chats is.
let sideMenuChatsFade: CGFloat = 18

/// The side menu's frame: its five parts, top to bottom.
public struct SideMenu<Brand: View, Top: View, Places: View, Chats: View, Foot: View>: View {
    let shown: AnyHashable?
    let brand: Brand
    let top: Top
    let places: Places
    let chats: Chats
    let foot: Foot

    /// The menu, each part handed in. `chats` is the chats' heading and
    /// their rows. `shown` is the id of the row among the chats that is
    /// kept on screen, the page the window has open, if it is one of them.
    public init(
        shown: AnyHashable? = nil,
        @ViewBuilder brand: () -> Brand,
        @ViewBuilder top: () -> Top,
        @ViewBuilder places: () -> Places,
        @ViewBuilder chats: () -> Chats,
        @ViewBuilder foot: () -> Foot
    ) {
        self.shown = shown
        self.brand = brand()
        self.top = top()
        self.places = places()
        self.chats = chats()
        self.foot = foot()
    }

    /// The parts, with the chats taking the room between the places and the
    /// foot. The chats are the one part that grows with use, so they scroll.
    public var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            brand
            VStack(alignment: .leading, spacing: Space.inControl) { top }.padding(
                .top, Space.inCard)
            VStack(alignment: .leading, spacing: Space.inControl) { places }.padding(
                .top, Space.inCard)
            ScrollViewReader { scroller in
                ScrollView {
                    // Room under the last row, so it can scroll clear of the fade.
                    VStack(alignment: .leading, spacing: Space.inControl) { chats }
                        .padding(.bottom, sideMenuChatsFade)
                }
                // The open chat's row is scrolled to, as little as it takes,
                // so the owner sees where they are: an older chat's row is
                // below the first rows a short window shows.
                .task(id: shown) {
                    guard let shown else { return }
                    scroller.scrollTo(shown)
                }
                // The row Tab moved onto is scrolled to in the same way.
                .backgroundPreferenceValue(SideRowWithTheKeyboard.self) { row in
                    Color.clear.onChange(of: row) { _, row in
                        guard let row else { return }
                        scroller.scrollTo(row)
                    }
                }
            }
            .scrollIndicators(.never)
            // A list cut by the foot fades out, so the cut reads as the
            // list's edge rather than a row drawn wrong.
            .mask {
                VStack(spacing: 0) {
                    Rectangle()
                    LinearGradient(colors: [.black, .clear], startPoint: .top, endPoint: .bottom)
                        .frame(height: sideMenuChatsFade)
                }
            }
            // A scroll view gives up all its height first, so in a short
            // window the chats were squeezed to nothing, heading and all.
            // This floor keeps them on screen, and the window, which takes
            // its least size from its content, can be made no shorter.
            .frame(minHeight: sideMenuChatsLeastHeight)
            .padding(.top, Space.parts)
            VStack(alignment: .leading, spacing: Space.inControl) { foot }.padding(
                .top, Space.inCard)
        }
        .sideMenuFrame(top: 14)
    }
}

/// The side menu of the settings: the way back, then the settings' pages
/// under their heading.
public struct SettingsMenu<Back: View, Pages: View>: View {
    let heading: AppWords
    let back: Back
    let pages: Pages

    /// The menu: the heading over the pages, the way back, and the pages.
    public init(
        _ heading: AppWords, @ViewBuilder back: () -> Back, @ViewBuilder pages: () -> Pages
    ) {
        self.heading = heading
        self.back = back()
        self.pages = pages()
    }

    /// The way back, then the pages under their heading.
    public var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            back
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(heading, .sideHeading).padding(.horizontal, Space.blocks).padding(
                    .bottom, Space.related)
                pages
            }
            .padding(.top, Space.parts)
            Spacer(minLength: 0)
        }
        .sideMenuFrame(top: 18)
    }
}

extension View {
    /// The ground, the width and the line at the right that both side menus
    /// share.
    fileprivate func sideMenuFrame(top: CGFloat) -> some View {
        padding(.top, top)
            .padding(.horizontal, Space.blocks)
            .padding(.bottom, Space.inCard)
            .frame(minWidth: 240, maxWidth: 280, maxHeight: .infinity, alignment: .top)
            .background(Palette.side)
            .overlay(alignment: .trailing) {
                Rectangle().fill(Palette.line).frame(width: 1)
            }
    }
}

/// The colour of the line under the name, by how the service is.
public enum BrandTone: Sendable {
    /// Running, starting, or not set up: quiet.
    case quiet
    /// Running, and kept on this Mac: a step less quiet.
    case kept
    /// The service needs the owner: safe mode, or a part is down.
    case needs
    /// Not running.
    case down
}

/// The name and the service's state, one control at the top of the side
/// menu, which opens the status page.
public struct SideBrand: View {
    let name: AppWords
    let line: AppWords
    let lamp: DotKind
    let tone: BrandTone
    let isHere: Bool
    let action: () -> Void

    /// The control: the name, the line under it in its tone, the lamp beside
    /// both, whether the status page is open, and what pressing it does.
    public init(
        _ name: AppWords, line: AppWords, lamp: DotKind, tone: BrandTone, isHere: Bool,
        action: @escaping () -> Void
    ) {
        self.name = name
        self.line = line
        self.lamp = lamp
        self.tone = tone
        self.isHere = isHere
        self.action = action
    }

    /// The lamp, then the name over the line. VoiceOver hears the name and
    /// the line as one, as the canvas labels the control.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                Dot(lamp, size: .size10).frame(width: 16)
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Text(verbatim: name.text).textStyle(.brand).foregroundStyle(Palette.ink)
                    Text(verbatim: line.text)
                        .textStyle(.small)
                        .foregroundStyle(toneColour)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.top, Space.related)
            .padding(.horizontal, Space.blocks)
            .padding(.bottom, Space.blocks)
            .background(
                RoundedRectangle(cornerRadius: Radius.control).fill(isHere ? Palette.hover : .clear)
            )
            .contentShape(RoundedRectangle(cornerRadius: Radius.control))
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        // The button's own label for VoiceOver: made a new element instead,
        // the control lost its press for VoiceOver and Voice Control.
        .accessibilityLabel(Text(verbatim: "\(name.text). \(line.text)"))
    }

    private var toneColour: Color {
        switch tone {
        case .quiet: Palette.ink3
        case .kept: Palette.ink2
        case .needs: Palette.amberInk
        case .down: Palette.fail
        }
    }
}

/// How deep a row of the side menu sits.
public enum SideItemLevel: Sendable {
    /// A place, or new chat, search and settings.
    case place
    /// A chat, or a folder of chats: a step quieter.
    case chat
    /// A chat inside an open folder: quieter, and set in under it.
    case chatInFolder
}

/// What a row of the side menu carries at its right. While the service is
/// not up, what the menu shows is what was saved when it stopped, and the
/// canvas draws those marks in grey.
public enum SideMark: Sendable {
    /// Nothing.
    case none
    /// How many things wait there.
    case count(AppWords)
    /// How many things waited there when the service stopped.
    case savedCount(AppWords)
    /// A dot: something there is asking the owner. The words are what
    /// VoiceOver says for the dot.
    case asking(AppWords)
    /// A grey dot: something there was asking when the service stopped.
    case wasAsking(AppWords)
}

/// A row of the side menu. Its words are the app's own, or a view of a
/// record's name, such as a chat's or a folder's, set in `sideItem`'s role.
public struct SideItem<Label: View>: View {
    let label: Label
    let icon: Icon?
    let level: SideItemLevel
    let isHere: Bool
    let mark: SideMark
    let privateMark: AppWords?
    let action: () -> Void
    @Environment(\.rowShowsDots) private var showsDots

    /// The row: perhaps an icon, how deep it sits, whether its page is open,
    /// what it carries at its right, what pressing it does, and its words as
    /// a view. A private chat carries a lock, which VoiceOver calls
    /// `privateMark`.
    public init(
        icon: Icon? = nil, level: SideItemLevel = .place, isHere: Bool, mark: SideMark = .none,
        privateMark: AppWords? = nil, action: @escaping () -> Void,
        @ViewBuilder label: () -> Label
    ) {
        self.label = label()
        self.icon = icon
        self.level = level
        self.isHere = isHere
        self.mark = mark
        self.privateMark = privateMark
        self.action = action
    }

    /// The row, as a plain button.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                if let icon {
                    IconView(icon, size: .size16).foregroundStyle(
                        isHere ? Palette.ink : Palette.ink3)
                }
                label
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if showsDots {
                    Color.clear.frame(width: rowDots - Space.inControl, height: 1)
                } else {
                    marks
                }
            }
            .padding(.vertical, level == .chatInFolder ? Space.inControl : Space.related)
            .padding(.leading, sideItemLeading(level))
            .padding(.trailing, Space.blocks)
            .background(
                RoundedRectangle(cornerRadius: Radius.control).fill(isHere ? Palette.hover : .clear)
            )
            .contentShape(RoundedRectangle(cornerRadius: Radius.control))
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .tellsTheSideMenuOfTheKeyboard()
    }

    @ViewBuilder private var marks: some View {
        if let privateMark {
            IconView(.lock, size: .size13)
                .foregroundStyle(Palette.ink3)
                .padding(.trailing, Space.inControl)
                .accessibilityElement()
                .accessibilityLabel(Text(verbatim: privateMark.text))
        }
        SideMarkView(mark: mark)
    }
}

extension SideItem where Label == Phrase {
    /// A row whose words the app wrote.
    public init(
        _ words: AppWords, icon: Icon? = nil, level: SideItemLevel = .place, isHere: Bool,
        mark: SideMark = .none, privateMark: AppWords? = nil, action: @escaping () -> Void
    ) {
        self.init(
            icon: icon, level: level, isHere: isHere, mark: mark, privateMark: privateMark,
            action: action
        ) { Phrase(words, .sideItem(level: level, isHere: isHere)) }
    }
}

extension TextRole {
    /// The words of a side row: semibold while its page is open, and a step
    /// quieter for a chat or a folder than for a place.
    public static func sideItem(level: SideItemLevel, isHere: Bool) -> TextRole {
        TextRole(
            isHere ? .body.semibold : .body,
            isHere || level == .place ? Palette.ink : Palette.ink2)
    }
}

/// The mark at a side row's right.
private struct SideMarkView: View {
    let mark: SideMark
    @Environment(\.accessibilityDifferentiateWithoutColor) private var withoutColour

    var body: some View {
        switch mark {
        case .none: EmptyView()
        case .count(let count): countPill(count, ground: Palette.amberBg, words: Palette.amberInk)
        case .savedCount(let count): countPill(count, ground: Palette.fill, words: Palette.ink3)
        case .asking(let said): askingDot(said, colour: Palette.amber)
        case .wasAsking(let said): askingDot(said, colour: Palette.soft)
        }
    }

    private func countPill(_ count: AppWords, ground: Color, words: Color) -> some View {
        Text(verbatim: count.text)
            .textStyle(.small.semibold)
            .foregroundStyle(words)
            .padding(.horizontal, Space.related)
            .frame(minWidth: 20)
            .background(RoundedRectangle(cornerRadius: Radius.control).fill(ground))
    }

    /// The dot of a place where something asks. With the Mac's
    /// Differentiate Without Color on, it is a diamond, so it is not told
    /// apart by its colour alone.
    private func askingDot(_ said: AppWords, colour: Color) -> some View {
        Group {
            if withoutColour {
                RoundedRectangle(cornerRadius: Radius.mark).fill(colour)
                    .rotationEffect(.degrees(45)).scaleEffect(0.85)
            } else {
                Circle().fill(colour)
            }
        }
        .frame(width: 6, height: 6)
        .padding(.trailing, Space.related)
        .accessibilityElement()
        .accessibilityLabel(Text(verbatim: said.text))
    }
}

/// The heading over the side menu's chats, with perhaps a small control at
/// its right, such as the new folder's.
public struct SideHeading<Trailing: View>: View {
    let words: AppWords
    let trailing: Trailing

    /// The heading and its control.
    public init(_ words: AppWords, @ViewBuilder trailing: () -> Trailing = { EmptyView() }) {
        self.words = words
        self.trailing = trailing()
    }

    /// The heading, then the control.
    public var body: some View {
        HStack(spacing: 0) {
            Phrase(words, .sideHeading).frame(maxWidth: .infinity, alignment: .leading)
            trailing
        }
        .frame(minHeight: 23)
        .padding(.leading, Space.blocks)
        .padding(.trailing, Space.related)
        .padding(.bottom, Space.related)
        // A control at its right, such as the new folder's, is brought into
        // sight with the heading when Tab moves onto it.
        .sideMenuRow(words)
    }
}

/// The quiet line in place of the chats when there are none yet.
public struct SideNote: View {
    let words: AppWords

    /// The line.
    public init(_ words: AppWords) {
        self.words = words
    }

    /// The line, set in as far as the rows' words.
    public var body: some View {
        Phrase(words, .sideNote).padding(.vertical, Space.inControl).padding(
            .horizontal, Space.blocks)
    }
}

extension View {
    /// Sets a field in the place of a `SideItem`, its words where the row's
    /// were and as tall as the row, so nothing moves when one takes the
    /// other's place.
    public func sideItemField(level: SideItemLevel) -> some View {
        padding(.vertical, level == .chatInFolder ? 0 : Space.inControl)
            .padding(.leading, sideItemLeading(level) - Space.related)
            .padding(.trailing, Space.inControl)
    }
}

/// How far the words of a side row at this level are set in.
func sideItemLeading(_ level: SideItemLevel) -> CGFloat {
    level == .chatInFolder ? Space.parts : Space.blocks
}
