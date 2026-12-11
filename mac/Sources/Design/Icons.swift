// swift-format-ignore-file
// Written from the canvas's icons by a script the public repo does not hold.
// Do not edit it by hand: the script writes it again when the icons change.

import SwiftUI

/// The canvas's line icons, by the canvas's own names.
public enum Icon: CaseIterable, Sendable {
    case plus
    case search
    case activity
    case clock
    case sliders
    case up
    case back
    case close
    case chev
    case down
    case check
    case memory
    case link
    case trend
    case out
    case code
    case lock
    case book
    case folder
    case folderPlus
    case dots
}

extension Icon {
    /// Every line of the icon, on the canvas's 16-point square. A filled
    /// part is drawn as a line too, as the canvas strokes it.
    var lines: Path {
        var path = Path()
        switch self {
        case .plus:
            path.move(to: CGPoint(x: 8, y: 3))
            path.addLine(to: CGPoint(x: 8, y: 13))
            path.move(to: CGPoint(x: 3, y: 8))
            path.addLine(to: CGPoint(x: 13, y: 8))
        case .search:
            path.addEllipse(in: CGRect(x: 2.5, y: 2.5, width: 9, height: 9))
            path.move(to: CGPoint(x: 10.5, y: 10.5))
            path.addLine(to: CGPoint(x: 14, y: 14))
        case .activity:
            path.move(to: CGPoint(x: 1.5, y: 8))
            path.addLine(to: CGPoint(x: 5, y: 8))
            path.addLine(to: CGPoint(x: 6.5, y: 4))
            path.addLine(to: CGPoint(x: 9.5, y: 12))
            path.addLine(to: CGPoint(x: 11, y: 8))
            path.addLine(to: CGPoint(x: 14.5, y: 8))
        case .clock:
            path.addEllipse(in: CGRect(x: 2, y: 2, width: 12, height: 12))
            path.move(to: CGPoint(x: 8, y: 4.5))
            path.addLine(to: CGPoint(x: 8, y: 8))
            path.addLine(to: CGPoint(x: 10.5, y: 9.5))
        case .sliders:
            path.move(to: CGPoint(x: 2, y: 5))
            path.addLine(to: CGPoint(x: 14, y: 5))
            path.move(to: CGPoint(x: 2, y: 11))
            path.addLine(to: CGPoint(x: 14, y: 11))
            path.addEllipse(in: CGRect(x: 4.3, y: 3.3, width: 3.4, height: 3.4))
            path.addEllipse(in: CGRect(x: 8.3, y: 9.3, width: 3.4, height: 3.4))
        case .up:
            path.move(to: CGPoint(x: 8, y: 13))
            path.addLine(to: CGPoint(x: 8, y: 3))
            path.move(to: CGPoint(x: 3.5, y: 7.5))
            path.addLine(to: CGPoint(x: 8, y: 3))
            path.addLine(to: CGPoint(x: 12.5, y: 7.5))
        case .back:
            path.move(to: CGPoint(x: 10, y: 3))
            path.addLine(to: CGPoint(x: 5, y: 8))
            path.addLine(to: CGPoint(x: 10, y: 13))
        case .close:
            path.move(to: CGPoint(x: 4, y: 4))
            path.addLine(to: CGPoint(x: 12, y: 12))
            path.move(to: CGPoint(x: 12, y: 4))
            path.addLine(to: CGPoint(x: 4, y: 12))
        case .chev:
            path.move(to: CGPoint(x: 6, y: 3))
            path.addLine(to: CGPoint(x: 11, y: 8))
            path.addLine(to: CGPoint(x: 6, y: 13))
        case .down:
            path.move(to: CGPoint(x: 3.5, y: 6))
            path.addLine(to: CGPoint(x: 8, y: 10.5))
            path.addLine(to: CGPoint(x: 12.5, y: 6))
        case .check:
            path.move(to: CGPoint(x: 3, y: 8.5))
            path.addLine(to: CGPoint(x: 6.2, y: 11.7))
            path.addLine(to: CGPoint(x: 13, y: 4.8))
        case .memory:
            path.move(to: CGPoint(x: 4, y: 2.5))
            path.addLine(to: CGPoint(x: 12, y: 2.5))
            path.addCurve(to: CGPoint(x: 13, y: 3.5), control1: CGPoint(x: 12.5523, y: 2.5), control2: CGPoint(x: 13, y: 2.9477))
            path.addLine(to: CGPoint(x: 13, y: 12.5))
            path.addCurve(to: CGPoint(x: 12, y: 13.5), control1: CGPoint(x: 13, y: 13.0523), control2: CGPoint(x: 12.5523, y: 13.5))
            path.addLine(to: CGPoint(x: 4, y: 13.5))
            path.addCurve(to: CGPoint(x: 3, y: 12.5), control1: CGPoint(x: 3.4477, y: 13.5), control2: CGPoint(x: 3, y: 13.0523))
            path.addLine(to: CGPoint(x: 3, y: 3.5))
            path.addCurve(to: CGPoint(x: 4, y: 2.5), control1: CGPoint(x: 3, y: 2.9477), control2: CGPoint(x: 3.4477, y: 2.5))
            path.closeSubpath()
            path.move(to: CGPoint(x: 5.5, y: 6))
            path.addLine(to: CGPoint(x: 10.5, y: 6))
            path.move(to: CGPoint(x: 5.5, y: 9))
            path.addLine(to: CGPoint(x: 8.5, y: 9))
        case .link:
            path.move(to: CGPoint(x: 6.5, y: 9.5))
            path.addLine(to: CGPoint(x: 9.5, y: 6.5))
            path.move(to: CGPoint(x: 7.5, y: 4.5))
            path.addLine(to: CGPoint(x: 8.5, y: 3.5))
            path.addCurve(to: CGPoint(x: 11.7678, y: 3.7322), control1: CGPoint(x: 9.4953, y: 2.7535), control2: CGPoint(x: 10.888, y: 2.8525))
            path.addCurve(to: CGPoint(x: 12, y: 7), control1: CGPoint(x: 12.6475, y: 4.612), control2: CGPoint(x: 12.7465, y: 6.0047))
            path.addLine(to: CGPoint(x: 11, y: 8))
            path.move(to: CGPoint(x: 8.5, y: 11.5))
            path.addLine(to: CGPoint(x: 7.5, y: 12.5))
            path.addCurve(to: CGPoint(x: 4.2322, y: 12.2678), control1: CGPoint(x: 6.5047, y: 13.2465), control2: CGPoint(x: 5.112, y: 13.1475))
            path.addCurve(to: CGPoint(x: 4, y: 9), control1: CGPoint(x: 3.3525, y: 11.388), control2: CGPoint(x: 3.2535, y: 9.9953))
            path.addLine(to: CGPoint(x: 5, y: 8))
        case .trend:
            path.move(to: CGPoint(x: 2, y: 11.5))
            path.addLine(to: CGPoint(x: 6, y: 7.5))
            path.addLine(to: CGPoint(x: 8.5, y: 10))
            path.addLine(to: CGPoint(x: 14, y: 4.5))
            path.move(to: CGPoint(x: 10, y: 4.5))
            path.addLine(to: CGPoint(x: 14, y: 4.5))
            path.addLine(to: CGPoint(x: 14, y: 8.5))
        case .out:
            path.move(to: CGPoint(x: 6.5, y: 3.5))
            path.addLine(to: CGPoint(x: 4, y: 3.5))
            path.addCurve(to: CGPoint(x: 3, y: 4.5), control1: CGPoint(x: 3.4477, y: 3.5), control2: CGPoint(x: 3, y: 3.9477))
            path.addLine(to: CGPoint(x: 3, y: 12))
            path.addCurve(to: CGPoint(x: 4, y: 13), control1: CGPoint(x: 3, y: 12.5523), control2: CGPoint(x: 3.4477, y: 13))
            path.addLine(to: CGPoint(x: 11.5, y: 13))
            path.addCurve(to: CGPoint(x: 12.5, y: 12), control1: CGPoint(x: 12.0523, y: 13), control2: CGPoint(x: 12.5, y: 12.5523))
            path.addLine(to: CGPoint(x: 12.5, y: 9.5))
            path.move(to: CGPoint(x: 9.5, y: 3))
            path.addLine(to: CGPoint(x: 13, y: 3))
            path.addLine(to: CGPoint(x: 13, y: 6.5))
            path.move(to: CGPoint(x: 13, y: 3))
            path.addLine(to: CGPoint(x: 7.5, y: 8.5))
        case .code:
            path.move(to: CGPoint(x: 5.5, y: 4.5))
            path.addLine(to: CGPoint(x: 2, y: 8))
            path.addLine(to: CGPoint(x: 5.5, y: 11.5))
            path.move(to: CGPoint(x: 10.5, y: 4.5))
            path.addLine(to: CGPoint(x: 14, y: 8))
            path.addLine(to: CGPoint(x: 10.5, y: 11.5))
        case .lock:
            path.addRoundedRect(in: CGRect(x: 3.5, y: 7, width: 9, height: 6.5), cornerSize: CGSize(width: 1.2, height: 1.2))
            path.move(to: CGPoint(x: 5.5, y: 7))
            path.addLine(to: CGPoint(x: 5.5, y: 5))
            path.addCurve(to: CGPoint(x: 8, y: 2.5), control1: CGPoint(x: 5.5, y: 3.6193), control2: CGPoint(x: 6.6193, y: 2.5))
            path.addCurve(to: CGPoint(x: 10.5, y: 5), control1: CGPoint(x: 9.3807, y: 2.5), control2: CGPoint(x: 10.5, y: 3.6193))
            path.addLine(to: CGPoint(x: 10.5, y: 7))
        case .book:
            path.move(to: CGPoint(x: 8, y: 4.3))
            path.addCurve(to: CGPoint(x: 2.5, y: 3.2), control1: CGPoint(x: 6.8, y: 3.5), control2: CGPoint(x: 5.2, y: 3.2))
            path.addLine(to: CGPoint(x: 2.5, y: 11.8))
            path.addCurve(to: CGPoint(x: 8, y: 12.9), control1: CGPoint(x: 5.2, y: 11.8), control2: CGPoint(x: 6.8, y: 12.1))
            path.addCurve(to: CGPoint(x: 13.5, y: 11.8), control1: CGPoint(x: 9.2, y: 12.1), control2: CGPoint(x: 10.8, y: 11.8))
            path.addLine(to: CGPoint(x: 13.5, y: 3.2))
            path.addCurve(to: CGPoint(x: 8, y: 4.3), control1: CGPoint(x: 10.8, y: 3.2), control2: CGPoint(x: 9.2, y: 3.5))
            path.closeSubpath()
            path.move(to: CGPoint(x: 8, y: 4.3))
            path.addLine(to: CGPoint(x: 8, y: 12.9))
        case .folder:
            path.move(to: CGPoint(x: 2, y: 4.5))
            path.addCurve(to: CGPoint(x: 3, y: 3.5), control1: CGPoint(x: 2, y: 3.9477), control2: CGPoint(x: 2.4477, y: 3.5))
            path.addLine(to: CGPoint(x: 6, y: 3.5))
            path.addLine(to: CGPoint(x: 7.5, y: 5))
            path.addLine(to: CGPoint(x: 13, y: 5))
            path.addCurve(to: CGPoint(x: 14, y: 6), control1: CGPoint(x: 13.5523, y: 5), control2: CGPoint(x: 14, y: 5.4477))
            path.addLine(to: CGPoint(x: 14, y: 12))
            path.addCurve(to: CGPoint(x: 13, y: 13), control1: CGPoint(x: 14, y: 12.5523), control2: CGPoint(x: 13.5523, y: 13))
            path.addLine(to: CGPoint(x: 3, y: 13))
            path.addCurve(to: CGPoint(x: 2, y: 12), control1: CGPoint(x: 2.4477, y: 13), control2: CGPoint(x: 2, y: 12.5523))
            path.closeSubpath()
        case .folderPlus:
            path.move(to: CGPoint(x: 2, y: 4.5))
            path.addCurve(to: CGPoint(x: 3, y: 3.5), control1: CGPoint(x: 2, y: 3.9477), control2: CGPoint(x: 2.4477, y: 3.5))
            path.addLine(to: CGPoint(x: 6, y: 3.5))
            path.addLine(to: CGPoint(x: 7.5, y: 5))
            path.addLine(to: CGPoint(x: 13, y: 5))
            path.addCurve(to: CGPoint(x: 14, y: 6), control1: CGPoint(x: 13.5523, y: 5), control2: CGPoint(x: 14, y: 5.4477))
            path.addLine(to: CGPoint(x: 14, y: 12))
            path.addCurve(to: CGPoint(x: 13, y: 13), control1: CGPoint(x: 14, y: 12.5523), control2: CGPoint(x: 13.5523, y: 13))
            path.addLine(to: CGPoint(x: 3, y: 13))
            path.addCurve(to: CGPoint(x: 2, y: 12), control1: CGPoint(x: 2.4477, y: 13), control2: CGPoint(x: 2, y: 12.5523))
            path.closeSubpath()
            path.move(to: CGPoint(x: 8, y: 7.3))
            path.addLine(to: CGPoint(x: 8, y: 10.7))
            path.move(to: CGPoint(x: 6.3, y: 9))
            path.addLine(to: CGPoint(x: 9.7, y: 9))
        case .dots:
            path.addEllipse(in: CGRect(x: 2.5, y: 7, width: 2, height: 2))
            path.addEllipse(in: CGRect(x: 7, y: 7, width: 2, height: 2))
            path.addEllipse(in: CGRect(x: 11.5, y: 7, width: 2, height: 2))
        }
        return path
    }

    /// The icon's filled parts, on the same square.
    var fills: Path {
        var path = Path()
        switch self {
        case .sliders:
            path.addEllipse(in: CGRect(x: 4.3, y: 3.3, width: 3.4, height: 3.4))
            path.addEllipse(in: CGRect(x: 8.3, y: 9.3, width: 3.4, height: 3.4))
        case .dots:
            path.addEllipse(in: CGRect(x: 2.5, y: 7, width: 2, height: 2))
            path.addEllipse(in: CGRect(x: 7, y: 7, width: 2, height: 2))
            path.addEllipse(in: CGRect(x: 11.5, y: 7, width: 2, height: 2))
        default:
            break
        }
        return path
    }
}
