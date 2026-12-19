// The canvas's three typefaces and its text styles. Figtree is the interface's
// typeface, Newsreader the headings', and IBM Plex Mono is for code and for a
// value the app does not know. The app carries all three, under their SIL Open
// Font Licences, and never fetches one. A typeface that fails to load is drawn
// in the system's own typeface of the same kind instead.

import AppKit
import CoreText
import SwiftUI

/// A text size of the canvas, in points.
///
/// The canvas names no size, so each is named by its points. The list is
/// closed: a size the canvas does not have cannot be written.
public enum TextSize: CGFloat, Sendable, CaseIterable {
    case size11Half = 11.5
    case size12 = 12
    case size12Half = 12.5
    case size13 = 13
    case size13Half = 13.5
    case size14 = 14
    case size14Half = 14.5
    case size15 = 15
    case size15Half = 15.5
    case size16 = 16
    case size16Half = 16.5
    case size17 = 17
    case size18 = 18
    case size21 = 21
    case size24 = 24
    case size26 = 26
    case size33 = 33
    case size38 = 38
}

/// A line height of the canvas: the distance from one line's baseline to the
/// next, in points. Named by its points, as `TextSize` is.
public enum LineHeight: CGFloat, Sendable, CaseIterable {
    case line18 = 18
    case line20 = 20
    case line21 = 21
    case line22 = 22
    case line23 = 23
    case line24 = 24
    case line25 = 25
    case line26 = 26
    case line28 = 28
    case line32 = 32
    case line40 = 40
    case line46 = 46
}

/// How much closer the letters stand than the typeface sets them, as a part
/// of the text's size. The canvas draws its big headings and one big figure
/// a little tighter.
public enum Tracking: CGFloat, Sendable {
    case none = 0
    case slight = -0.005
    case tight = -0.01
}

/// A weight of the interface's typeface. The canvas uses three.
public enum UIWeight: Sendable {
    case regular, medium, semibold

    var weight: Weight {
        switch self {
        case .regular: .regular
        case .medium: .medium
        case .semibold: .semibold
        }
    }
}

/// A weight of the mono typeface. The canvas uses two.
public enum MonoWeight: Sendable {
    case regular, medium

    var weight: Weight {
        switch self {
        case .regular: .regular
        case .medium: .medium
        }
    }
}

/// A weight, by the number a typeface's weight axis takes.
enum Weight: CGFloat, Sendable {
    case regular = 400
    case medium = 500
    case semibold = 600

    /// The system typeface's weight of the same name.
    var system: Font.Weight {
        switch self {
        case .regular: .regular
        case .medium: .medium
        case .semibold: .semibold
        }
    }
}

/// The canvas's three typefaces, by what each is for.
enum Family: Sendable {
    /// Figtree.
    case ui
    /// Newsreader.
    case head
    /// IBM Plex Mono.
    case mono
}

/// One way the canvas sets text: a typeface at a weight, a size, a line
/// height and a tracking.
public struct TextStyle: Sendable, Equatable {
    let family: Family
    let weight: Weight
    let size: TextSize
    let lineHeight: LineHeight
    let tracking: Tracking

    /// Text in the interface's typeface, Figtree.
    public static func ui(
        _ size: TextSize, _ weight: UIWeight = .regular, line: LineHeight,
        tracking: Tracking = .none
    ) -> TextStyle {
        TextStyle(
            family: .ui, weight: weight.weight, size: size, lineHeight: line, tracking: tracking)
    }

    /// Text in the mono typeface, IBM Plex Mono.
    public static func mono(
        _ size: TextSize, _ weight: MonoWeight = .regular, line: LineHeight
    ) -> TextStyle {
        TextStyle(
            family: .mono, weight: weight.weight, size: size, lineHeight: line, tracking: .none)
    }

    // The headings. The canvas sets Newsreader in five places only, so each
    // is named for its place and no other heading can be written.

    /// The app's name at the top of the side menu.
    public static let brand = TextStyle(
        family: .head, weight: .medium, size: .size18, lineHeight: .line22, tracking: .slight)
    /// The title of a drawer, which opens over the right of the page.
    public static let drawerTitle = TextStyle(
        family: .head, weight: .medium, size: .size21, lineHeight: .line28, tracking: .none)
    /// The title of a card that stands alone on a page.
    public static let cardTitle = TextStyle(
        family: .head, weight: .regular, size: .size24, lineHeight: .line32, tracking: .none)
    /// The title of a plain page.
    public static let pageTitle = TextStyle(
        family: .head, weight: .regular, size: .size33, lineHeight: .line40, tracking: .tight)
    /// The big greeting of the home page and of each step of setting up.
    public static let greeting = TextStyle(
        family: .head, weight: .regular, size: .size38, lineHeight: .line46, tracking: .tight)
}

/// The typefaces' files, which the app carries in this target's resources.
public enum Typefaces {
    /// The files, by name, without the `.ttf`.
    static let files = ["Figtree", "Newsreader", "IBMPlexMono-Regular", "IBMPlexMono-Medium"]

    /// Makes the carried typefaces usable by this run of the app. It may be
    /// called again, from any thread: the files load once, and a call made
    /// while they load waits for them.
    ///
    /// - Returns: The files that did not load. The caller says so in its log.
    ///   Text set in one of them is drawn in the system's typeface instead.
    public static func load() -> [String] {
        carried.notLoaded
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

/// The four-letter names of the variable typefaces' axes, as numbers.
private let weightAxis: UInt32 = 0x7767_6874  // "wght"
private let opticalSizeAxis: UInt32 = 0x6F70_737A  // "opsz"

extension TextStyle {
    /// The font: the carried typeface when it loaded, the system's otherwise.
    public var font: Font {
        font(scale: 1)
    }

    /// The font at the owner's text size, as a share of the canvas's.
    func font(scale: CGFloat) -> Font {
        carriedFont(scale: scale).map { Font($0) } ?? systemFont(scale: scale)
    }

    /// The PostScript name of the face the typeface's file holds. Figtree's
    /// and Newsreader's files are variable typefaces: one face whose weight,
    /// and for Newsreader whose optical size, is set by its axes.
    private var postScriptName: String {
        switch family {
        case .ui: "Figtree-Light"
        case .head: "Newsreader16pt-Regular"
        case .mono: weight == .regular ? "IBMPlexMono-Regular" : "IBMPlexMono-Medium"
        }
    }

    /// The values to set on the face's axes. A browser sets Newsreader's
    /// optical size to the text's size, within the axis's range, and the
    /// canvas was drawn by a browser.
    private var axes: [(axis: UInt32, value: CGFloat)] {
        switch family {
        case .ui: [(weightAxis, weight.rawValue)]
        case .head:
            [(weightAxis, weight.rawValue), (opticalSizeAxis, min(max(size.rawValue, 6), 72))]
        case .mono: []
        }
    }

    /// The carried face at this style's size and weight, or nil when its
    /// typeface did not load.
    func carriedFont(scale: CGFloat = 1) -> CTFont? {
        guard let face = Typefaces.face(named: postScriptName) else { return nil }
        let descriptor = axes.reduce(face) { descriptor, setting in
            CTFontDescriptorCreateCopyWithVariation(
                descriptor, NSNumber(value: setting.axis) as CFNumber, setting.value)
        }
        return CTFontCreateWithFontDescriptor(descriptor, size.rawValue * scale, nil)
    }

    /// The system's typeface of the same kind, for a typeface that did not load.
    private func systemFont(scale: CGFloat) -> Font {
        let design: Font.Design =
            switch family {
            case .ui: .default
            case .head: .serif
            case .mono: .monospaced
            }
        return .system(size: size.rawValue * scale, weight: weight.system, design: design)
    }
}

extension View {
    /// Sets this view's text in one of the canvas's text styles.
    public func textStyle(_ style: TextStyle) -> some View {
        modifier(TextStyleLook(style: style))
    }
}

/// A text style set on a view. The typeface is found when the view is
/// drawn, not when it is made, so a view made before the typefaces load
/// still draws in them: the gallery makes a view, then loads them.
private struct TextStyleLook: ViewModifier {
    let style: TextStyle
    @Environment(\.textScale) private var scale

    func body(content: Content) -> some View {
        content
            .font(style.font(scale: scale))
            .lineHeight(.exact(points: style.lineHeight.rawValue * scale))
            .tracking(style.tracking.rawValue * style.size.rawValue * scale)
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
    /// spacing times the scale. At 1 it is this text.
    public func atTextScale(_ scale: CGFloat) -> NSAttributedString {
        guard scale != 1 else { return self }
        let scaled = NSMutableAttributedString(attributedString: self)
        let whole = NSRange(location: 0, length: scaled.length)
        scaled.enumerateAttributes(in: whole) { attributes, range, _ in
            if let font = attributes[.font] as? NSFont {
                scaled.addAttribute(
                    .font, value: font.withSize(font.pointSize * scale), range: range)
            }
            if let lines = attributes[.paragraphStyle] as? NSParagraphStyle,
                let bigger = lines.mutableCopy() as? NSMutableParagraphStyle
            {
                bigger.minimumLineHeight = lines.minimumLineHeight * scale
                bigger.maximumLineHeight = lines.maximumLineHeight * scale
                scaled.addAttribute(.paragraphStyle, value: bigger, range: range)
            }
            if let kern = attributes[.kern] as? CGFloat {
                scaled.addAttribute(.kern, value: kern * scale, range: range)
            }
        }
        return scaled
    }
}
