// A small optimized program whose real stack the symbolication test names.
// `pick` is always inlined into `outer`, so its frame exists only in the debug symbols.
import Foundation
import MachO

struct Box { var items: [Int] }

@inline(never) func capture() -> [UInt] {
    Thread.callStackReturnAddresses.map { $0.uintValue }
}

var captured: [UInt] = []

@inline(__always) func pick(_ box: Box, _ index: Int) -> Int {
    if index == 2 {
        captured = capture() // MARK: pick
    }
    return box.items[index]
}

@inline(never) func outer(_ box: Box, _ count: Int) -> Int {
    var total = 0
    for index in 0..<count {
        total &+= pick(box, index) // MARK: outer
    }
    return total
}

@inline(never) func entry(_ count: Int) -> Int {
    let box = Box(items: Array(0..<count))
    return outer(box, count) &+ 1 // MARK: entry
}

let total = entry(CommandLine.arguments.count + 3)
let load = UInt(bitPattern: Int(bitPattern: _dyld_get_image_header(0)))
print("{\"load\": \(load), \"total\": \(total), \"addresses\": \(captured)}")
