import XCTest
@testable import OpenSpeakerEQ

final class EqCalculatorTests: XCTestCase {

    func testSpeakerCatalogLoading() {
        let catalog = SpeakerCatalog.shared
        XCTAssertFalse(catalog.speakers.isEmpty, "El catálogo no debe estar vacío")
        XCTAssertTrue(catalog.speakers.count >= 2, "Debe contener al menos los bocinas/audífonos de fallback o JSON")
        let headphones = catalog.search(query: "", deviceClass: "headphone")
        XCTAssertFalse(headphones.isEmpty, "Debe contener perfiles de audífonos")
    }

    func testDspCalculatorPreGainCeiling() {
        let spk = SpeakerCatalog.shared.speakers[0]
        let result = EqCalculator.calculateDspProfile(
            speaker: spk,
            deviceClass: "speaker",
            presetId: "music",
            userOffsetsDb: [12, 12, 12, 12, 12, 12, 12, 12, 12, 12]
        )

        XCTAssertTrue(result.preGainDb >= -9.0 && result.preGainDb <= 0.0, "La pre-ganancia debe estar limitada entre -9.0 y 0.0 dB (valor actual: \(result.preGainDb))")
        XCTAssertEqual(result.bandsHz.count, 10, "Debe tener 10 bandas ISO")
        XCTAssertEqual(result.finalGains.count, 10, "Debe tener 10 ganancias finales")
    }

    func testHeadphonePresetsAndSibilanceGuard() {
        let catalog = SpeakerCatalog.shared
        let hpSpk = catalog.speakers.first(where: { $0.inferredDeviceClass == "headphone" }) ?? catalog.speakers[0]

        let result = EqCalculator.calculateDspProfile(
            speaker: hpSpk,
            deviceClass: "headphone",
            presetId: "harman_smooth",
            sibilanceGuardEnabled: true
        )

        XCTAssertNotNil(result.sibilanceGuard, "Debe incluir estado de guarda de sibilancia")
        XCTAssertEqual(result.hpfHz, 25, "HPF para audífonos debe ser 25 Hz")
    }
}
