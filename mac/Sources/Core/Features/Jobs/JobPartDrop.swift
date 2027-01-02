// Where a part that is dragged would land: on the side under the pointer, before
// the first part whose middle is under it. All places are measured on the same
// surface, as the page is drawn now.

import Foundation
import LinkRecords

/// Where the parts and the sides of a job's page are drawn.
public struct JobPageFrames: Sendable {
    /// Each part on the page now.
    public var parts: [JobPart: CGRect] = [:]
    /// The two columns, whether or not a part stands in one.
    public var columns: [JobPageSide: CGRect] = [:]

    /// A page with nothing drawn yet.
    public init() {}
}

/// Where the part lands when it is let go at `pointer`. Nil before the columns
/// are drawn.
public func jobPartPlace(
    of part: JobPart, at pointer: CGPoint, in layout: JobLayout, frames: JobPageFrames
) -> JobPartPlace? {
    guard let side = side(at: pointer, frames) else { return nil }
    let others = layout[side].filter { $0 != part && frames.parts[$0] != nil }
    let under = others.first { pointer.y < (frames.parts[$0]?.middle ?? 0) }
    return JobPartPlace(side, before: under)
}

private func side(at pointer: CGPoint, _ frames: JobPageFrames) -> JobPageSide? {
    guard let left = frames.columns[.left], let right = frames.columns[.right] else { return nil }
    guard pointer.y >= min(left.top, right.top) else { return .top }
    // In a narrow window one column stands under the other.
    if right.top >= left.bottom { return pointer.y < right.top ? .left : .right }
    return pointer.x < (left.rightEdge + right.leftEdge) / 2 ? .left : .right
}

// On a Mac Foundation shows only where a rectangle starts and its size. Its
// sides come with CoreGraphics, which this part of the app may not use.
extension CGRect {
    fileprivate var top: Double { Double(origin.y) }
    fileprivate var middle: Double { Double(origin.y + size.height / 2) }
    fileprivate var bottom: Double { Double(origin.y + size.height) }
    fileprivate var leftEdge: Double { Double(origin.x) }
    fileprivate var rightEdge: Double { Double(origin.x + size.width) }
}
