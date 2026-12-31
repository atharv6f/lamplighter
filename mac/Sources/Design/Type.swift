// The app's text styles. Words are set in SF Pro and code in SF Mono, the Mac's
// own typefaces, so the app reads like Finder and Settings beside it.
// Newsreader, which the app carries under its SIL Open Font Licence and never
// fetches, sets names and titles: the greeting, a page's title, a card's or a
// part's, and the app's name. If Newsreader fails to load, the system's serif
// sets them.

import AppKit
import CoreText
import Foundation
import SwiftUI

/// A weight, by the number a typeface's weight axis takes. Two only:
/// regular for reading, semibold for a heading, a row's name and the model's
/// own bold. Apple advises against light weights, and a medium reads as bold
/// that did not quite happen.
enum Weight: CGFloat, Sendable {
    case regular = 400
    case semibold = 600

    /// The system typeface's weight of the same name.
    var system: Font.Weight {
        switch self {
        case .regular: .regular
        case .semibold: .semibold
        }
    }

    /// The weight as AppKit names it.
    var appKit: NSFont.Weight {
        switch self {
        case .regular: .regular
        case .semibold: .semibold
        }
    }
}

/// The app's three typefaces, by what each is for.
enum Family: Sendable {
    /// SF Pro, the Mac's own typeface, for words.
    case words
    /// Newsreader, for names and titles.
    case titles
    /// SF Mono, the Mac's own typeface for code.
    case code
}

/// How far under the baseline Newsreader's longest tails reach, as a part of
/// the size: its g and its y end 530 of the em's 2,000 units below.
private let newsreaderTails: CGFloat = 0.265

/// One way the app sets text: a typeface at a weight, a size, a line height
/// and a tracking.
public struct TextStyle: Sendable, Equatable {
    let family: Family
    let weight: Weight
    /// The size, in points.
    let size: CGFloat
    /// The distance from one line's baseline to the next, in points.
    let lineHeight: CGFloat
    /// How much closer the letters stand than the typeface sets them, as a
    /// part of the size. SF Pro already tightens its letters as it grows, so
    /// only Newsreader's big lines set one.
    let tracking: CGFloat

    // The nine styles. Each has one job, so a screen picks the job, not a
    // size, and two screens that show the same kind of thing cannot drift
    // apart. Eight sizes and two weights in all: titles 38, 31 and 20, an
    // answer 16, a group's heading and long text 15, body text 13, small text
    // 12, and the app's name 19.

    /// The home page's greeting and each step of setting up.
    public static let greeting = TextStyle(
        family: .titles, weight: .regular, size: 38, lineHeight: 46, tracking: -0.005)
    /// The title at the top of a page.
    public static let pageTitle = TextStyle(
        family: .titles, weight: .regular, size: 31, lineHeight: 38, tracking: -0.005)
    /// A card's, a drawer's or a panel's title, and a reply's first heading.
    public static let title = TextStyle(
        family: .titles, weight: .regular, size: 20, lineHeight: 26, tracking: 0)
    /// A group inside a page, and a reply's smaller headings.
    public static let heading = TextStyle(
        family: .words, weight: .semibold, size: 15, lineHeight: 20, tracking: 0)
    /// Lamplighter's answer in a chat, which is what the page is for.
    public static let answer = TextStyle(
        family: .words, weight: .regular, size: 16, lineHeight: 25, tracking: 0)
    /// Text read at length: a message, the lead line under a title.
    /// The lines stand 1.6 times the size apart, which long text needs.
    public static let reading = TextStyle(
        family: .words, weight: .regular, size: 15, lineHeight: 24, tracking: 0)
    /// Everything else: rows, values, buttons, fields, menus.
    public static let body = TextStyle(
        family: .words, weight: .regular, size: 13, lineHeight: 18, tracking: 0)
    /// The line under a row's name, times, counts and hints. Nothing is
    /// smaller.
    public static let small = TextStyle(
        family: .words, weight: .regular, size: 12, lineHeight: 16, tracking: 0)
    /// Code, a path or a command, and nothing else.
    public static let code = TextStyle(
        family: .code, weight: .regular, size: 13, lineHeight: 20, tracking: 0)

    /// The app's name at the top of the side menu.
    public static let brand = TextStyle(
        family: .titles, weight: .regular, size: 19, lineHeight: 24, tracking: 0)

    // The set-up's own five. Its window shows one sentence and a button or
    // two on a drawing, so it sets them larger than any page does.

    /// The first words the app ever says.
    public static let hello = TextStyle(
        family: .titles, weight: .regular, size: 46, lineHeight: 52, tracking: 0)
    /// What the man on the street says.
    public static let spoken = TextStyle(
        family: .titles, weight: .regular, size: 36, lineHeight: 42, tracking: 0)
    /// The line after his first words, and what he says on the tour.
    public static let spokenAfter = TextStyle(
        family: .titles, weight: .regular, size: 33, lineHeight: 41, tracking: 0)
    /// The words of a button and of a sign there.
    public static let streetButton = TextStyle(
        family: .words, weight: .semibold, size: 21, lineHeight: 26, tracking: 0)
    /// The smaller lines there.
    public static let streetSmall = TextStyle(
        family: .words, weight: .regular, size: 18, lineHeight: 26, tracking: 0)

    /// The nine styles and the app's name, for the tests and the gallery.
    public static let all: [TextStyle] = [
        .greeting, .pageTitle, .title, .heading, .answer, .reading, .body, .small, .code, .brand,
    ]

    /// The same style in semibold: a row's name, a group's label, the
    /// model's own bold in a reply.
    public var semibold: TextStyle {
        TextStyle(
            family: family, weight: .semibold, size: size, lineHeight: lineHeight,
            tracking: tracking)
    }

    /// The same line in SF Mono, at nine tenths of the size and never under
    /// the smallest: code inside a line of words, an id, a host. SF Mono's
    /// letters stand wider and taller than SF Pro's at one size, so this
    /// keeps the line even.
    public var inMono: TextStyle {
        TextStyle(
            family: .code, weight: .regular, size: max((size * 0.9).rounded(), Self.small.size),
            lineHeight: lineHeight, tracking: 0)
    }
}

/// Newsreader's file, which the app carries in this target's resources.
public enum Typefaces {
    /// The files, by name, without the `.ttf`.
    static let files = ["Newsreader"]

    /// Makes the carried typeface usable by this run of the app. It may be
    /// called again, from any thread: the file loads once, and a call made
    /// while it loads waits for it.
    ///
    /// - Returns: The files that did not load. The caller says so in its log.
    ///   Text set in one of them is drawn in the system's serif instead.
    public static func load() -> [String] {
        carried.notLoaded
    }

    /// Newsreader's family name, as a page's style names it.
    public static let titlesFamily = "Newsreader"

    /// Newsreader's file, for a page that WebKit draws in a process of its
    /// own, which doesn't know the typefaces the app loads.
    public static func titlesFile() -> Data? {
        Bundle.module.url(
            forResource: titlesFamily, withExtension: "ttf", subdirectory: "Fonts"
        ).flatMap { FileManager.default.contents(atPath: $0.path) }
    }

    /// The face a carried file holds, by its PostScript name, or nil when
    /// its file did not load.
    static func face(named name: String) -> CTFontDescriptor? {
        carried.faces[name]
    }

    /// The carried faces and the files that did not load, read the first
    /// time either is asked for. Swift makes a static constant once, and any
    /// other thread asking meanwhile waits. A face is kept as the descriptor
    /// its file gives rather than found again by its name: on a Mac, a face
    /// asked for by name just after its file was registered sometimes came
    /// back as the system's. CoreText's descriptors never change once made,
    /// so any thread may read them, which Swift cannot see for itself.
    nonisolated(unsafe) private static let carried = readFiles()

    private static func readFiles() -> (faces: [String: CTFontDescriptor], notLoaded: [String]) {
        var faces: [String: CTFontDescriptor] = [:]
        var notLoaded: [String] = []
        for file in files {
            guard
                let url = Bundle.module.url(
                    forResource: file, withExtension: "ttf", subdirectory: "Fonts"),
                let found = CTFontManagerCreateFontDescriptorsFromURL(url as CFURL)
                    as? [CTFontDescriptor],
                !found.isEmpty, register(url)
            else {
                notLoaded.append(file)
                continue
            }
            for face in found {
                if let name = CTFontDescriptorCopyAttribute(face, kCTFontNameAttribute) as? String {
                    faces[name] = face
                }
            }
        }
        return (faces, notLoaded)
    }

    /// Registers the file for this run, so the typeface is also known by
    /// its name, as AppKit's text fields look it up.
    private static func register(_ url: URL) -> Bool {
        var error: Unmanaged<CFError>?
        if CTFontManagerRegisterFontsForURL(url as CFURL, .process, &error) {
            return true
        }
        guard let failure = error?.takeRetainedValue() else { return false }
        return CFErrorGetCode(failure) == CTFontManagerError.alreadyRegistered.rawValue
    }
}

/// The four-letter names of Newsreader's axes, as numbers.
private let weightAxis: UInt32 = 0x7767_6874  // "wght"
private let opticalSizeAxis: UInt32 = 0x6F70_737A  // "opsz"

extension TextStyle {
    /// The font at the canvas's text size.
    public var font: Font {
        font(scale: 1)
    }

    /// The font at the owner's text size, as a share of the canvas's.
    func font(scale: CGFloat) -> Font {
        switch family {
        case .words: .system(size: size * scale, weight: weight.system)
        case .code: .system(size: size * scale, weight: weight.system, design: .monospaced)
        case .titles:
            carriedFont(scale: scale).map { Font($0) }
                ?? .system(size: size * scale, weight: weight.system, design: .serif)
        }
    }

    /// The font as AppKit's, for the text views drawn with AppKit.
    func appKitFont(scale: CGFloat = 1) -> NSFont {
        switch family {
        case .words: .systemFont(ofSize: size * scale, weight: weight.appKit)
        case .code: .monospacedSystemFont(ofSize: size * scale, weight: weight.appKit)
        case .titles:
            carriedFont(scale: scale).map { $0 as NSFont }
                ?? Self.systemSerif(size: size * scale, weight: weight.appKit)
        }
    }

    /// The system's serif, for a title when Newsreader did not load.
    private static func systemSerif(size: CGFloat, weight: NSFont.Weight) -> NSFont {
        let plain = NSFont.systemFont(ofSize: size, weight: weight)
        guard let serif = plain.fontDescriptor.withDesign(.serif) else { return plain }
        return NSFont(descriptor: serif, size: size) ?? plain
    }

    /// Newsreader at this style's size and weight, or nil when the style is
    /// not a title's or the file did not load. Newsreader is a variable
    /// typeface: one face whose weight and optical size its axes set. A
    /// browser sets the optical size to the text's size, within the axis's
    /// range, and the canvas was drawn by a browser.
    func carriedFont(scale: CGFloat = 1) -> CTFont? {
        guard family == .titles, let face = Typefaces.face(named: "Newsreader16pt-Regular")
        else { return nil }
        let axes: [(axis: UInt32, value: CGFloat)] = [
            (weightAxis, weight.rawValue), (opticalSizeAxis, min(max(size, 6), 72)),
        ]
        let descriptor = axes.reduce(face) { descriptor, setting in
            CTFontDescriptorCreateCopyWithVariation(
                descriptor, NSNumber(value: setting.axis) as CFNumber, setting.value)
        }
        return CTFontCreateWithFontDescriptor(descriptor, size * scale, nil)
    }
}

extension View {
    /// Sets this view's text in one of the app's text styles.
    public func textStyle(_ style: TextStyle) -> some View {
        modifier(TextStyleLook(style: style))
    }
}

/// A text style set on a view. The typeface is found when the view is
/// drawn, not when it is made, so a view made before Newsreader loads still
/// draws in it: the gallery makes a view, then loads it.
private struct TextStyleLook: ViewModifier {
    let style: TextStyle
    @Environment(\.textScale) private var scale

    func body(content: Content) -> some View {
        if style.family == .titles {
            set(content).textRenderer(WholeTails(below: newsreaderTails * style.size * scale))
        } else {
            set(content)
        }
    }

    private func set(_ content: Content) -> some View {
        content
            .font(style.font(scale: scale))
            .lineHeight(.exact(points: style.lineHeight * scale))
            .tracking(style.tracking * style.size * scale)
    }
}

/// Draws each line as it is, with room under it for the tails of its g, p and
/// y. SwiftUI cuts what a text draws outside its lines, and Newsreader's tails
/// reach under its styles' lines. No letter moves and no height
/// changes.
private struct WholeTails: TextRenderer {
    let below: CGFloat

    var displayPadding: EdgeInsets {
        EdgeInsets(top: 0, leading: 0, bottom: below, trailing: 0)
    }

    func draw(layout: Text.Layout, in context: inout GraphicsContext) {
        for line in layout { context.draw(line) }
    }
}

extension EnvironmentValues {
    /// The owner's text size, as a share of the canvas's: 1 draws the
    /// canvas's sizes. The window's View menu sets it.
    @Entry public var textScale: CGFloat = 1
}

/// The text sizes the View menu steps through, as shares of the canvas's.
public enum TextScale {
    /// The sizes, smallest first; the canvas's own is 1.
    public static let steps: [CGFloat] = [0.9, 1, 1.1, 1.2, 1.35, 1.5]

    /// The next size up from this one, or the same at the largest.
    public static func bigger(than scale: CGFloat) -> CGFloat {
        steps.first { $0 > scale + 0.001 } ?? steps[steps.count - 1]
    }

    /// The next size down from this one, or the same at the smallest.
    public static func smaller(than scale: CGFloat) -> CGFloat {
        steps.last { $0 < scale - 0.001 } ?? steps[0]
    }

    /// The size kept between the smallest and the largest step. The size is
    /// kept in the app's defaults, which another program can write, so a
    /// size the menu never sets draws at the nearest end, and one that is not
    /// a number at the canvas's own.
    public static func within(_ scale: CGFloat) -> CGFloat {
        guard scale.isFinite else { return 1 }
        return min(max(scale, steps[0]), steps[steps.count - 1])
    }
}

extension NSAttributedString {
    /// This text at the owner's text size: each font, line height and letter
    /// spacing, and each indent, times the scale. At 1 it is this text.
    public func atTextScale(_ scale: CGFloat) -> NSAttributedString {
        guard scale != 1 else { return self }
        let scaled = NSMutableAttributedString(attributedString: self)
        let whole = NSRange(location: 0, length: scaled.length)
        scaled.enumerateAttributes(in: whole) { attributes, range, _ in
            if let font = attributes[.font] as? NSFont {
                // Made again from its whole description, so settings such as
                // even figures stay with the bigger size.
                let bigger =
                    NSFont(descriptor: font.fontDescriptor, size: font.pointSize * scale)
                    ?? font.withSize(font.pointSize * scale)
                scaled.addAttribute(.font, value: bigger, range: range)
            }
            if let lines = attributes[.paragraphStyle] as? NSParagraphStyle,
                let bigger = lines.mutableCopy() as? NSMutableParagraphStyle
            {
                bigger.minimumLineHeight = lines.minimumLineHeight * scale
                bigger.maximumLineHeight = lines.maximumLineHeight * scale
                // A list's words start past its marker, which grows with it.
                bigger.firstLineHeadIndent = lines.firstLineHeadIndent * scale
                bigger.headIndent = lines.headIndent * scale
                bigger.defaultTabInterval = lines.defaultTabInterval * scale
                bigger.tabStops = lines.tabStops.map {
                    NSTextTab(textAlignment: $0.alignment, location: $0.location * scale)
                }
                scaled.addAttribute(.paragraphStyle, value: bigger, range: range)
            }
            if let kern = attributes[.kern] as? CGFloat {
                scaled.addAttribute(.kern, value: kern * scale, range: range)
            }
        }
        return scaled
    }
}
