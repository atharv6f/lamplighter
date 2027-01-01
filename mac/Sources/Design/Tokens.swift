// The canvas's colours, radii, spaces and shadows, each named once. A view
// names one of these and never writes a colour, a radius, a space or a
// shadow of its own. The colours keep the names the canvas's generator gives
// them. A radius and a space are named by what they do, and a shadow by where
// the canvas puts it. The quiet colours have a deeper value for the Mac's
// Increase Contrast.
//
// Each colour has a second value for the dark look, which the canvas names in
// Settings and does not draw. Its grounds and greys are those the canvas gives
// the iPhone's dark screens, and the rest were picked to read as well on them.

import AppKit
import SwiftUI

/// The canvas's colours.
///
/// They sit in a namespace of their own rather than on `Color`, because
/// SwiftUI already has a `Color.teal` and a `.fill` style, and a name here
/// that met one of those would quietly draw SwiftUI's colour instead.
public enum Palette {
    // The 22 colours the generator names.

    /// The page.
    public static let bg = rgb(0xFBFAF8, dark: 0x171614)
    /// What stands on the page: a card, a field, a menu.
    public static let sheet = rgb(0xFFFFFF, dark: 0x211F1D)
    /// The side menu.
    public static let side = rgb(Tones.side)
    /// A soft area inside a page: a code box, a quiet band.
    public static let fill = rgb(0xF4F2EE, dark: 0x252320)
    /// A row under the pointer.
    public static let hover = rgb(0xEFEDE9, dark: 0x292724)
    /// The row of a side menu whose page is open.
    public static let picked = rgb(0xEAE8E3, dark: 0x302D2A)
    /// The choice that is made among a few side by side, which stands on `fill`
    /// or `picked` and is the lighter of the two in both looks.
    public static let segment = rgb(0xFFFFFF, dark: 0x47423D)
    /// A message the owner wrote.
    public static let bubble = rgb(0xEFEDE8, dark: 0x2B2926)
    /// A card's border and a rule between rows.
    public static let line = rgb(Tones.line)
    /// A rule inside a soft card.
    public static let line2 = rgb(Tones.line2)
    /// A mark or a control that is at rest.
    public static let soft = rgb(Tones.soft)
    /// The main text.
    public static let ink = rgb(0x2B2D2E, dark: 0xF1EEE8)
    /// Text one step quieter.
    public static let ink2 = rgb(Tones.ink2)
    /// Text two steps quieter. A little darker than the canvas's 0x6B6E70,
    /// which fell under 4.5 to 1 on a row that is open or under the pointer;
    /// the difference is hard to see, but every pair now passes.
    public static let ink3 = rgb(Tones.ink3)
    /// What needs the owner, and nothing else.
    public static let amber = rgb(0xC08A35, dark: 0xE5AE55)
    /// The ground of a band or a card that needs the owner.
    public static let amberBg = rgb(0xF6F0E4, dark: 0x2F2619)
    /// Text on that ground, and the words "Needs you".
    public static let amberInk = rgb(0x7A5A20, dark: 0xE9BC70)
    /// The app's own colour: the lamp, the one thing to do on a page, a link,
    /// running well and passed.
    public static let teal = rgb(0x3F6672, dark: 0x7DBBB4)
    /// A failure.
    public static let fail = rgb(0xA24A2C, dark: 0xEB9A7D)
    /// The ground of a band or a card about a failure.
    public static let failBg = rgb(0xF8EFEA, dark: 0x34221B)
    /// Text on that ground.
    public static let failInk = rgb(0x77452F, dark: 0xEDB5A0)
    /// The ground of a line a change adds, as `failBg` is of one it
    /// removes.
    public static let addedBg = rgb(0xE9F1EC, dark: 0x1D2B23)
    /// The dark ground of a shown secret or of a message that wasn't sent.
    public static let night = rgb(0x1B1917, dark: 0x2F2C29)
    /// A raised part on the dark ground.
    public static let night2 = rgb(Tones.night2)
    /// A border on the dark ground.
    public static let nline = rgb(Tones.nline)
    /// Text on the dark ground.
    public static let ntext = rgb(0xF3F0EA)
    /// Quieter text on the dark ground.
    public static let ntext2 = rgb(Tones.ntext2)

    // The colours the generator writes inside single screens and pieces.

    /// What stands on a control in the app's own colour or in ink: its words,
    /// its icon and a switch's knob.
    public static let onStrong = rgb(0xFFFFFF, dark: 0x171614)
    /// A letter on an account's stamp, and the knob of a switch that is off.
    public static let white = rgb(0xFFFFFF)
    /// The border of a band about a failure, and of a control that throws
    /// something away.
    public static let failLine = rgb(Tones.failLine)
    /// The halo round the dot of a step that is working.
    public static let workHalo = rgb(0x3F6672, opacity: 0.14, dark: 0x7DBBB4, darkOpacity: 0.18)
    /// The halo round the dot of what is happening now in a chat or a job.
    public static let nowHalo = rgb(0x3F6672, opacity: 0.14, dark: 0x7DBBB4, darkOpacity: 0.18)
    /// The halo round the lamp while Lamplighter runs well.
    public static let lampHalo = rgb(0x3F6672, opacity: 0.13, dark: 0x7DBBB4, darkOpacity: 0.18)
    /// The halo round the lamp while the service itself needs the owner.
    public static let lampNeedsHalo = rgb(
        0xC08A35, opacity: 0.20, dark: 0xE5AE55, darkOpacity: 0.24)

    /// Over the window while a sheet waits for an answer.
    public static let scrim = rgb(0x2B2D2E, opacity: 0.18, dark: 0x000000, darkOpacity: 0.45)

    /// Over the window while an image is shown large.
    public static let imageScrim = rgb(
        0x2B2D2E, opacity: 0.38, dark: 0x000000, darkOpacity: 0.60)

    /// Every second row of a table in a reply.
    public static let rowTint = rgb(0xF7F5F2, dark: 0x1D1C1A)
    /// Every second row of a table on the dark ground.
    public static let nrowTint = rgb(0x221F1C, dark: 0x35322E)

    // The grounds and the marks of the tiles accounts are drawn in, so each
    // is told from the others at a glance.

    /// The tile of something Lamplighter made or changed, whose mark is in the
    /// app's own colour.
    public static let ownTile = rgb(0xE8EFF0, dark: 0x20343A)
    /// A mail account's tile, and the mark on it.
    public static let mailTile = rgb(0xFBEAE4, dark: 0x3B241D)
    /// The mark on that tile.
    public static let mailMark = rgb(0xA5402A, dark: 0xF0A08A)
    /// A calendar's tile.
    public static let calendarTile = rgb(0xE7EEF8, dark: 0x1E2A3B)
    /// The mark on that tile.
    public static let calendarMark = rgb(0x2B5C9E, dark: 0x8FB6EA)
    /// The tile of an account of messages.
    public static let messagesTile = rgb(0xF2E8F1, dark: 0x352334)
    /// The mark on that tile.
    public static let messagesMark = rgb(0x6F3169, dark: 0xD79AD0)
    /// The tile under GitHub's mark, which is black.
    public static let githubTile = rgb(0xE8EAED, dark: 0x33302D)

    /// The grounds of the round stamps that tell one account from another,
    /// under a white letter.
    public static let stamps = [
        rgb(0x596B2F), rgb(0x7B5877), rgb(0x86581C), rgb(0x2F6B66), rgb(0x4C6E91), rgb(0x994A35),
    ]

    // The colours of code, by what each part is. Each reads at 4.5 to 1 or
    // more on a code block's ground: the first ones on the side's colour,
    // the night ones on night2.

    /// Words the language keeps for itself, such as `def` or `return`.
    public static let codeKeyword = rgb(0x8A3B8F, dark: 0xD7A1DA)
    /// The name a function or a type is given where it is made.
    public static let codeTitle = rgb(0x1F5C99, dark: 0x93BDEB)
    /// A type or a name the language gives, such as `int`.
    public static let codeType = rgb(0x7A4E00, dark: 0xDDB868)
    /// A string, and a line a change adds.
    public static let codeString = rgb(0x2F6B2F, dark: 0x9FCC92)
    /// A number.
    public static let codeNumber = rgb(0x9A4A00, dark: 0xEFA772)
    /// A line a change removes.
    public static let codeRemoved = rgb(0xAD4827, dark: 0xF09A80)
    /// Words the language keeps for itself, on the dark ground.
    public static let ncodeKeyword = rgb(0xD7A1DA)
    /// A name where it is made, on the dark ground.
    public static let ncodeTitle = rgb(0x93BDEB)
    /// A type, on the dark ground.
    public static let ncodeType = rgb(0xDDB868)
    /// A string, and a line a change adds, on the dark ground.
    public static let ncodeString = rgb(0x9FCC92)
    /// A number, on the dark ground.
    public static let ncodeNumber = rgb(0xEFA772)
    /// A line a change removes, on the dark ground.
    public static let ncodeRemoved = rgb(0xF09A80)

    /// The ground of a code block as a web page writes it, and whether it is
    /// dark: the page a diagram is drawn in takes the ground of the block it
    /// is shown in.
    public struct PageGround: Hashable, Sendable {
        /// The colour, as `#` and six hex digits.
        public let css: String
        /// Whether what is drawn on it must be light.
        public let isDark: Bool
    }

    /// The ground of a code block that stands on `ground` in the look drawn.
    public static func pageGround(on ground: Ground, in look: ColorScheme) -> PageGround {
        let tone = ground == .night ? Tones.night2 : Tones.side
        return PageGround(
            css: css(look == .dark ? tone.dark : tone.light),
            isDark: ground == .night || look == .dark)
    }

    /// A colour written as a web page writes it: `#` and six hex digits.
    static func css(_ hex: UInt32) -> String {
        let digits = String(hex, radix: 16, uppercase: true)
        return "#" + String(repeating: "0", count: 6 - digits.count) + digits
    }

    // A colour the Mac gives, not the canvas.

    /// The ring round the field the keyboard is in: the Mac's own focus
    /// colour, which follows the owner's accent colour in System Settings.
    public static let focusRing = Color(nsColor: .keyboardFocusIndicatorColor)

    /// A colour from its sRGB value written as six hex digits, as the
    /// canvas writes it, the same in both looks.
    static func rgb(_ hex: UInt32, opacity: Double = 1) -> Color {
        Color(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: opacity
        )
    }

    /// A colour with a value for each look.
    static func rgb(
        _ light: UInt32, opacity: Double = 1, dark: UInt32, darkOpacity: Double = 1
    ) -> Color {
        inEachLook { look in
            Tone.isDark(look) ? rgb(dark, opacity: darkOpacity) : rgb(light, opacity: opacity)
        }
    }

    /// A colour that also stands out more while the Mac's Increase Contrast
    /// is on: quiet text further from its ground, and rules and borders
    /// strong enough to see.
    static func rgb(_ tone: Tone) -> Color {
        inEachLook { look in rgb(tone.value(in: look)) }
    }

    /// A colour picked anew for the look it is drawn in.
    private static func inEachLook(
        _ colour: @escaping @Sendable (NSAppearance.Name?) -> Color
    ) -> Color {
        Color(
            nsColor: NSColor(name: nil) { appearance in
                NSColor(colour(appearance.bestMatch(from: Tone.looks)))
            })
    }

    /// A colour of the canvas as AppKit's own kind of colour, for the two
    /// text views drawn with AppKit: the composer's field and the text that
    /// can be selected.
    static func forAppKit(_ colour: Color) -> NSColor {
        NSColor(colour)
    }
}

/// A colour's values: in the light look, in the dark one, and in each while the
/// Mac's Increase Contrast is on.
struct Tone: Sendable {
    let light: UInt32
    let dark: UInt32
    let lightContrast: UInt32
    let darkContrast: UInt32

    /// The looks a value is picked for. While Increase Contrast is on, AppKit
    /// draws the look an app has in its higher-contrast form by itself.
    static let looks: [NSAppearance.Name] = [
        .aqua, .darkAqua, .accessibilityHighContrastAqua, .accessibilityHighContrastDarkAqua,
    ]

    /// Whether the look AppKit matched is a dark one.
    static func isDark(_ look: NSAppearance.Name?) -> Bool {
        look == .darkAqua || look == .accessibilityHighContrastDarkAqua
    }

    /// The value to draw in the look AppKit matched.
    func value(in look: NSAppearance.Name?) -> UInt32 {
        switch look {
        case .darkAqua?: dark
        case .accessibilityHighContrastAqua?: lightContrast
        case .accessibilityHighContrastDarkAqua?: darkContrast
        default: light
        }
    }
}

/// The colours that Increase Contrast changes, and the two a web page takes
/// too, by the names they have in `Palette`.
enum Tones {
    static let line = Tone(
        light: 0xEFEDE8, dark: 0x33302C, lightContrast: 0x948E85, darkContrast: 0x7A746B)
    static let line2 = Tone(
        light: 0xE6E3DD, dark: 0x3A3733, lightContrast: 0x8E887F, darkContrast: 0x7F7970)
    static let soft = Tone(
        light: 0xD9D7D2, dark: 0x4A4640, lightContrast: 0x7F7970, darkContrast: 0x857F75)
    static let ink2 = Tone(
        light: 0x46494B, dark: 0xC4BFB7, lightContrast: 0x2E3032, darkContrast: 0xE2DDD5)
    static let ink3 = Tone(
        light: 0x63686B, dark: 0xA9A39A, lightContrast: 0x46494B, darkContrast: 0xCBC5BB)
    static let nline = Tone(
        light: 0x3B3731, dark: 0x4E4943, lightContrast: 0x77716A, darkContrast: 0x938C82)
    static let ntext2 = Tone(
        light: 0xB8B2A8, dark: 0xC2BCB2, lightContrast: 0xE2DDD5, darkContrast: 0xE2DDD5)
    static let failLine = Tone(
        light: 0xE9C3B6, dark: 0x6B4032, lightContrast: 0xC07A63, darkContrast: 0xB5735C)
    static let side = Tone(
        light: 0xF5F4F1, dark: 0x1C1B19, lightContrast: 0xF5F4F1, darkContrast: 0x1C1B19)
    static let night2 = Tone(
        light: 0x272420, dark: 0x3A3632, lightContrast: 0x272420, darkContrast: 0x3A3632)
}

/// The corner radii, in points: four sizes, the bigger the thing, the bigger
/// its corner, so small differences between pages cannot read as untidy.
///
/// A round mark is a `Circle` and a pill is a `Capsule`, so neither has a
/// radius here.
public enum Radius {
    /// The shape of a mark itself, not a box's corner: the square of a
    /// failure, the square in a stop control.
    public static let mark: CGFloat = 2
    /// Inline code, a small chip, a control with only an icon, a menu's row.
    public static let small: CGFloat = 6
    /// A button, a field, a code block.
    public static let control: CGFloat = 10
    /// A card, a menu, a list.
    public static let card: CGFloat = 14
    /// A message the owner wrote, and the composer.
    public static let large: CGFloat = 20
}

/// The space between and inside things, in points: seven numbers, so the
/// eye sees what belongs together. A space is named by the job it most often
/// does, and a view picks the nearest job.
public enum Space {
    /// Inside a control, and between lines that belong together.
    public static let inControl: CGFloat = 4
    /// Between related things: an icon and its words, a row's parts.
    public static let related: CGFloat = 8
    /// Between the blocks of a reply, and between rows.
    public static let blocks: CGFloat = 12
    /// Inside a card or a field's box.
    public static let inCard: CGFloat = 16
    /// Between cards.
    public static let cards: CGFloat = 24
    /// Between the parts of a page.
    public static let parts: CGFloat = 32
    /// Between the biggest parts of a page, and round the page itself.
    public static let page: CGFloat = 48
}

/// The colours of the street at night that the set-up is drawn on, and of the
/// words and the buttons over it. They are the street's alone, so they are not
/// among the app's own.
public enum StreetPalette {
    /// The sky, from the top down to the roofs.
    public static let sky = Gradient(stops: [
        .init(color: Palette.rgb(0x1B323C), location: 0),
        .init(color: Palette.rgb(0x2F5561), location: 0.42),
        .init(color: Palette.rgb(0x7F7F83), location: 0.68),
        .init(color: Palette.rgb(0xD89C78), location: 0.88),
    ])
    /// A star.
    public static let star = Palette.rgb(0xFFFFFF, opacity: 0.6)
    /// The houses far behind.
    public static let farHouse = Palette.rgb(0x4A6670, opacity: 0.55)
    /// The houses of the street.
    public static let house = Palette.rgb(0x182B33)
    /// A window with no light in it.
    public static let window = Palette.rgb(0x22383F)
    /// The light of the lamps and of a window, and the one thing to press.
    public static let light = Palette.rgb(0xFFD48A)
    /// The ground, and a button that is not the one thing to press.
    public static let ground = Palette.rgb(0x101F26)
    /// The kerb.
    public static let kerb = Palette.rgb(0x2B444D)
    /// A lamp's post and its frame.
    public static let ironwork = Palette.rgb(0x0B161B)
    /// The glass of a lamp that is not lit.
    public static let pane = Palette.rgb(0x29424C)
    /// The glow round a flame, from the middle out.
    public static let glow = Gradient(stops: [
        .init(color: Palette.rgb(0xFFE3AE, opacity: 0.95), location: 0),
        .init(color: Palette.rgb(0xFFD48A, opacity: 0.5), location: 0.25),
        .init(color: Palette.rgb(0xFFC670, opacity: 0), location: 1),
    ])
    /// The light of a lamp on the ground.
    public static let pool = Palette.rgb(0xFFD48A, opacity: 0.26)
    /// The cat.
    public static let cat = Palette.rgb(0x0D1A20)
    /// The man's coat, from its dark sleeve to its lit front.
    public static let sleeve = Palette.rgb(0x8D3D31)
    /// The coat itself.
    public static let coat = Palette.rgb(0xA5493A)
    /// The coat's front.
    public static let coatFront = Palette.rgb(0xC4614C)
    /// His scarf.
    public static let scarf = Palette.rgb(0xE9B765)
    /// His face and his hand.
    public static let face = Palette.rgb(0xEBC7A3)
    /// His hat.
    public static let hat = Palette.rgb(0x1D3640)
    /// The pole he lights the lamps with.
    public static let pole = Palette.rgb(0xC9A676)
    /// His front leg. The other is in the ironwork's colour.
    public static let frontLeg = Palette.rgb(0x152A33)

    /// What he says is written on this.
    public static let speech = Palette.rgb(0xFBF6EA)
    /// The words he says, and the words on a sign.
    public static let ink = Palette.rgb(0x23292B)
    /// The quieter words under them.
    public static let ink2 = Palette.rgb(0x535A5C)
    /// Words on the button that is the one thing to press.
    public static let onLight = Palette.rgb(0x2B2418)
    /// A sign on a house.
    public static let sign = Palette.rgb(0xDDE3DF)
    /// A line of words straight on the street.
    public static let onStreet = Palette.rgb(0xE1E8E6)
    /// What was found in a house, straight on its wall.
    public static let onHouse = Palette.rgb(0xC3CFCF)

    /// The dark over the page the tour shows.
    public static let tourDark = Palette.rgb(0x12242C, opacity: 0.86)
    /// How the dark is taken away over what the tour shows, from the middle out.
    public static let tourHole = Gradient(stops: [
        .init(color: Palette.rgb(0x000000), location: 0),
        .init(color: Palette.rgb(0x000000), location: 0.68),
        .init(color: Palette.rgb(0x000000, opacity: 0), location: 1),
    ])
    /// The warm light round what the tour shows, from the middle out.
    public static let tourLight = Gradient(stops: [
        .init(color: Palette.rgb(0xFFD48A, opacity: 0.08), location: 0),
        .init(color: Palette.rgb(0xFFD48A, opacity: 0.22), location: 0.68),
        .init(color: Palette.rgb(0xFFD48A, opacity: 0), location: 1),
    ])
}

/// The spaces and the corners of the set-up's own large words and buttons,
/// which are drawn bigger than the app's pages.
public enum StreetSpace {
    /// Between the buttons in a column.
    public static let buttons: CGFloat = 10
    /// Beside the words of a button.
    public static let inButton: CGFloat = 28
    /// Beside the words of the one thing to press.
    public static let inMainButton: CGFloat = 38
    /// A button's corner.
    public static let button: CGFloat = 17
    /// Beside what he says.
    public static let speechSide: CGFloat = 30
    /// Over and under what he says.
    public static let speechEdge: CGFloat = 26
    /// Beside the tail of what he says, up to the first button.
    public static let besideTail: CGFloat = 70
    /// Under what he says in the tour, where his head is at the tail's foot.
    public static let overHead: CGFloat = 144
    /// The corner of what he says.
    public static let speech: CGFloat = 28
    /// The corner of a sign on a house.
    public static let sign: CGFloat = 9
    /// The corner of a sign that is pressed.
    public static let pressedSign: CGFloat = 12
}

/// A shadow, in the canvas's own terms: its colour, its blur and how far it
/// falls, in points.
public struct Shadow: Sendable, Equatable {
    /// The shadow's colour.
    public let color: Color
    /// The blur, as the canvas writes it.
    public let blur: CGFloat
    /// How far it falls to the right.
    public let x: CGFloat
    /// How far it falls down.
    public let y: CGFloat

    /// Under a card that stands on the page: an ask card, the composer, a
    /// card of the settings.
    public static let card = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.06, dark: 0x000000, darkOpacity: 0.30), blur: 14,
        x: 0, y: 2)
    /// Under the card that is picked in a list of cards.
    public static let picked = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.08, dark: 0x000000, darkOpacity: 0.35), blur: 10,
        x: 0, y: 2)
    /// Under a menu, which stands over the page.
    public static let menu = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.14, dark: 0x000000, darkOpacity: 0.50), blur: 36,
        x: 0, y: 10)
    /// At the left of a side panel that slides over the page.
    public static let drawer = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.08, dark: 0x000000, darkOpacity: 0.35), blur: 40,
        x: -18, y: 0)
}

extension View {
    /// Draws the canvas's shadow under this view.
    ///
    /// The canvas's blur is the CSS one, whose blur is twice the spread of
    /// the shadow's fall-off. SwiftUI's radius is that spread, so it is half
    /// the canvas's number.
    public func dropShadow(_ shadow: Shadow) -> some View {
        self.shadow(color: shadow.color, radius: shadow.blur / 2, x: shadow.x, y: shadow.y)
    }
}
