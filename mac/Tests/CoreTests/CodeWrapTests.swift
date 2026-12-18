// A wrapped line of code continues past its own indentation, so a long
// line never reads as one at a shallower level.

import Testing

@testable import Core

@Test func aWrappedLineContinuesOneStepPastItsOwnIndentation() {
    #expect(codeWrapColumn("def check(run, workspace):") == 4)
    #expect(codeWrapColumn("        return fail(\"Made-up words.\")") == 12)
    #expect(codeWrapColumn("\treturn passed()") == 8)
    #expect(codeWrapColumn("  \tx = 1") == 8)
    #expect(codeWrapColumn("    ") == 8)
    #expect(codeWrapColumn("") == 4)
}
