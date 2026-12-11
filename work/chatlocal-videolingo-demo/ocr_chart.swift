import Foundation
import Vision

let url = URL(fileURLWithPath: CommandLine.arguments[1])
for row in 0..<4 {
    for column in 0..<4 where row == 0 || row == 3 || column == 0 || column == 3 {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["zh-Hant", "zh-Hans", "en-US"]
        request.usesLanguageCorrection = false
        request.regionOfInterest = CGRect(x: Double(column) / 4, y: Double(3 - row) / 4, width: 0.25, height: 0.25)
        try VNImageRequestHandler(url: url).perform([request])
        let lines = (request.results ?? []).compactMap { observation in
            observation.topCandidates(1).first?.string
        }
        print("Hàng \(row + 1), cột \(column + 1): \(lines.joined(separator: " | "))")
    }
}
