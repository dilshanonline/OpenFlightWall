// Aircraft shapes, keyed by ICAO type code: what the side-profile drawing and the
// map silhouette need to know. Hand-written facts (lengths are published figures,
// rounded); no third-party data or artwork is copied. Types not listed fall back
// to aircraftClass()'s prefix rules and a family default.
// templates/index.html includes this file into its main script.
//
// Each entry: [family, length in metres, flags]
//   family  narrow | regional | widetwin | tri | quad | rearjet | bizjet | tprop |
//           light | lighttwin | milprop | miljet | fighter | heli | heli2 | glider
//   flags   space-separated:
//     T          T-tail                      hi / lo   wing position (overrides family)
//     sharklet / blended / raked / split / fence     wingtip style
//     hump       747 upper deck             double     A380 double deck
//     beluga     Beluga bulged cargo deck   dorsal     737-style dorsal fin
//     tri3       three rear engines (727, Falcon 50/7X/8X/900)
//     tailjet    third engine in the fin (MD-11, DC-10)
//     owe        over-wing engines (HondaJet)
//     twintail   twin fins (An-225)        e6         six engines (An-225)
//     fixed      fixed landing gear        tp         turboprop (filters list it as one)
const AIRCRAFT_TYPES = {
  // Airbus narrow-bodies
  A318: ['narrow', 31.4, 'fence'], A319: ['narrow', 33.8, 'fence'], A320: ['narrow', 37.6, 'fence'],
  A321: ['narrow', 44.5, 'fence'], A19N: ['narrow', 33.8, 'sharklet'], A20N: ['narrow', 37.6, 'sharklet'],
  A21N: ['narrow', 44.5, 'sharklet'],
  // Airbus wide-bodies
  A306: ['widetwin', 54.1, 'fence'], A30B: ['widetwin', 53.6, ''], A310: ['widetwin', 46.7, 'fence'],
  A332: ['widetwin', 58.8, 'blended'], A333: ['widetwin', 63.7, 'blended'],
  A338: ['widetwin', 58.8, 'sharklet'], A339: ['widetwin', 63.7, 'sharklet'],
  A359: ['widetwin', 66.8, 'blended'], A35K: ['widetwin', 73.8, 'blended'],
  A3ST: ['widetwin', 56.2, 'beluga blended'], A337: ['widetwin', 63.1, 'beluga blended'],
  A342: ['quad', 59.4, 'blended'], A343: ['quad', 63.7, 'blended'], A345: ['quad', 67.9, 'blended'],
  A346: ['quad', 75.4, 'blended'], A388: ['quad', 72.7, 'double fence'],
  // Airbus A220 (ex Bombardier CSeries)
  BCS1: ['regional', 35.0, 'blended'], BCS3: ['regional', 38.7, 'blended'],
  // Boeing narrow-bodies
  B712: ['rearjet', 37.8, 'T'], B721: ['narrow', 40.6, 'T tri3'], B722: ['narrow', 46.7, 'T tri3'],
  B732: ['narrow', 30.5, 'dorsal'], B733: ['narrow', 33.4, 'dorsal'], B734: ['narrow', 36.4, 'dorsal'],
  B735: ['narrow', 31.0, 'dorsal'], B736: ['narrow', 31.2, 'dorsal'], B737: ['narrow', 33.6, 'dorsal blended'],
  B738: ['narrow', 39.5, 'dorsal blended'], B739: ['narrow', 42.1, 'dorsal blended'],
  B37M: ['narrow', 35.6, 'dorsal split'], B38M: ['narrow', 39.5, 'dorsal split'],
  B39M: ['narrow', 42.2, 'dorsal split'], B3XM: ['narrow', 43.8, 'dorsal split'],
  B752: ['narrow', 47.3, 'blended'], B753: ['narrow', 54.4, 'blended'], P8: ['narrow', 39.5, 'dorsal raked'],
  // Boeing wide-bodies
  B762: ['widetwin', 48.5, ''], B763: ['widetwin', 54.9, 'blended'], B764: ['widetwin', 61.4, 'raked'],
  B772: ['widetwin', 63.7, ''], B773: ['widetwin', 73.9, ''], B77L: ['widetwin', 63.7, 'raked'],
  B77W: ['widetwin', 73.9, 'raked'], B778: ['widetwin', 70.9, 'raked'], B779: ['widetwin', 76.7, 'raked'],
  B788: ['widetwin', 56.7, 'raked'], B789: ['widetwin', 62.8, 'raked'], B78X: ['widetwin', 68.3, 'raked'],
  B741: ['quad', 70.6, 'hump'], B742: ['quad', 70.6, 'hump'], B743: ['quad', 70.6, 'hump'],
  B744: ['quad', 70.6, 'hump blended'], B748: ['quad', 76.3, 'hump raked'], B74S: ['quad', 56.3, 'hump'],
  K35R: ['quad', 41.5, ''],
  // McDonnell Douglas
  MD11: ['tri', 61.6, 'tailjet blended'], DC10: ['tri', 55.5, 'tailjet'],
  MD82: ['rearjet', 45.1, 'T'], MD83: ['rearjet', 45.1, 'T'], MD87: ['rearjet', 39.8, 'T'],
  MD88: ['rearjet', 45.1, 'T'], MD90: ['rearjet', 46.5, 'T'],
  // Embraer airliners
  E170: ['regional', 29.9, 'blended'], E75L: ['regional', 31.7, 'blended'], E75S: ['regional', 31.7, 'blended'],
  E190: ['regional', 36.2, 'blended'], E195: ['regional', 38.7, 'blended'],
  E290: ['regional', 36.3, 'raked'], E295: ['regional', 41.5, 'raked'],
  E135: ['rearjet', 26.3, 'T'], E145: ['rearjet', 29.9, 'T'], E45X: ['rearjet', 29.9, 'T blended'],
  // Bombardier regional jets
  CRJ1: ['rearjet', 26.8, 'T blended'], CRJ2: ['rearjet', 26.8, 'T blended'], CRJ7: ['rearjet', 32.5, 'T blended'],
  CRJ9: ['rearjet', 36.4, 'T blended'], CRJX: ['rearjet', 39.1, 'T blended'],
  // Other airliners
  B461: ['regional', 26.2, 'hi T e4'], B462: ['regional', 28.6, 'hi T e4'], B463: ['regional', 31.0, 'hi T e4'],
  RJ85: ['regional', 28.6, 'hi T e4'], RJ1H: ['regional', 31.0, 'hi T e4'],
  F70: ['rearjet', 30.9, 'T'], F100: ['rearjet', 35.5, 'T'],
  A148: ['regional', 29.1, 'hi T'], SU95: ['narrow', 29.9, ''], C919: ['narrow', 38.9, 'sharklet'],
  AJ27: ['rearjet', 33.5, 'T blended'], IL96: ['quad', 55.3, 'blended'],
  // Turboprop airliners
  AT43: ['tprop', 22.7, 'hi T'], AT45: ['tprop', 22.7, 'hi T'], AT46: ['tprop', 22.7, 'hi T'],
  AT72: ['tprop', 27.2, 'hi T'], AT75: ['tprop', 27.2, 'hi T'], AT76: ['tprop', 27.2, 'hi T'],
  DH8A: ['tprop', 22.3, 'hi T'], DH8B: ['tprop', 22.3, 'hi T'], DH8C: ['tprop', 25.7, 'hi T'],
  DH8D: ['tprop', 32.8, 'hi T'], DHC6: ['tprop', 15.8, 'hi fixed'], F50: ['tprop', 25.2, 'hi'],
  SF34: ['tprop', 19.7, 'lo'], SB20: ['tprop', 27.3, 'lo'], D328: ['tprop', 21.3, 'hi T'],
  L410: ['tprop', 14.4, 'hi fixed'], B190: ['tprop', 17.6, 'lo T'],
  BE20: ['tprop', 13.3, 'lo T'], B350: ['tprop', 14.2, 'lo T'], BE9L: ['tprop', 10.8, 'lo'],
  BN2T: ['lighttwin', 10.9, 'hi fixed tp'],
  // Military transports and others
  C130: ['milprop', 29.8, 'hi'], A400: ['milprop', 45.1, 'hi T'],
  C17: ['miljet', 53.0, 'hi T'], IL76: ['miljet', 46.6, 'hi T'], A124: ['miljet', 69.1, 'hi'],
  A225: ['miljet', 84.0, 'hi twintail e6'], EUFI: ['fighter', 15.96, ''], F35: ['fighter', 15.7, ''],
  // Business jets
  C510: ['bizjet', 12.4, 'T'], C525: ['bizjet', 13.0, ''], C25A: ['bizjet', 14.3, ''], C25B: ['bizjet', 15.6, ''],
  C25C: ['bizjet', 16.3, ''], C25M: ['bizjet', 13.0, ''], C550: ['bizjet', 14.4, ''], C560: ['bizjet', 14.9, ''],
  C56X: ['bizjet', 15.8, ''], C680: ['bizjet', 19.4, ''], C68A: ['bizjet', 18.9, 'T'], C700: ['bizjet', 22.3, 'T'],
  C750: ['bizjet', 22.0, 'T'], CL30: ['bizjet', 20.9, 'blended'], CL35: ['bizjet', 20.9, 'blended'],
  CL60: ['bizjet', 20.9, 'T blended'], CL85: ['rearjet', 26.8, 'T blended'],
  GLEX: ['bizjet', 30.3, 'T blended'], GL5T: ['bizjet', 29.5, 'T blended'], GL6T: ['bizjet', 30.3, 'T blended'],
  GL7T: ['bizjet', 33.8, 'T blended'], LJ35: ['bizjet', 14.8, 'T'], LJ40: ['bizjet', 16.8, 'T blended'],
  LJ45: ['bizjet', 17.7, 'T blended'], LJ60: ['bizjet', 17.9, 'T blended'], LJ75: ['bizjet', 17.7, 'T blended'],
  G280: ['bizjet', 20.3, 'blended'], GLF4: ['bizjet', 26.9, 'T blended'], GLF5: ['bizjet', 29.4, 'T blended'],
  GLF6: ['bizjet', 30.4, 'T blended'], GA5C: ['bizjet', 27.2, 'T blended'], GA6C: ['bizjet', 29.4, 'T blended'],
  FA50: ['bizjet', 18.5, 'tri3'], FA7X: ['bizjet', 23.2, 'tri3 blended'], FA8X: ['bizjet', 24.5, 'tri3 blended'],
  F900: ['bizjet', 20.2, 'tri3 blended'], FA6X: ['bizjet', 25.7, 'blended'], F2TH: ['bizjet', 20.2, 'blended'],
  E35L: ['bizjet', 26.3, 'T blended'], E50P: ['bizjet', 12.8, 'T'], E55P: ['bizjet', 15.6, 'T'],
  E545: ['bizjet', 19.7, 'T'], E550: ['bizjet', 20.7, 'T'], H25B: ['bizjet', 15.6, ''],
  HDJT: ['bizjet', 13.0, 'owe'], PC24: ['bizjet', 16.9, 'T'], PRM1: ['bizjet', 14.0, ''], BE40: ['bizjet', 14.8, 'T'],
  // Light aircraft, single engine
  C150: ['light', 7.3, 'hi fixed'], C152: ['light', 7.3, 'hi fixed'], C162: ['light', 6.9, 'hi fixed'],
  C172: ['light', 8.3, 'hi fixed'], C177: ['light', 8.4, 'hi fixed'], C182: ['light', 8.8, 'hi fixed'],
  C206: ['light', 8.6, 'hi fixed'], C208: ['light', 11.5, 'hi fixed tp'], C210: ['light', 8.6, 'hi'],
  PA18: ['light', 6.9, 'hi fixed'], J3: ['light', 6.8, 'hi fixed'], PC6: ['light', 10.9, 'hi fixed tp'],
  C42: ['light', 6.2, 'hi fixed'], P28A: ['light', 7.3, 'lo fixed'], P28R: ['light', 7.6, 'lo'],
  P32R: ['light', 8.4, 'lo'], PA24: ['light', 7.6, 'lo'], PA46: ['light', 8.8, 'lo'],
  SR20: ['light', 7.9, 'lo fixed'], SR22: ['light', 7.9, 'lo fixed'], S22T: ['light', 7.9, 'lo fixed'],
  DV20: ['light', 7.2, 'lo fixed'], DA40: ['light', 8.0, 'lo fixed'], BE35: ['light', 8.0, 'lo'],
  BE36: ['light', 8.4, 'lo'], M20P: ['light', 7.5, 'lo'], DR40: ['light', 7.1, 'lo fixed'],
  Y18T: ['light', 8.4, 'lo'], EV97: ['light', 6.0, 'lo fixed'], G115: ['light', 7.4, 'lo fixed'],
  AC11: ['light', 7.6, 'lo'], EUPA: ['light', 5.8, 'lo fixed'], PC12: ['light', 14.4, 'lo tp'],
  TBM7: ['light', 10.6, 'lo tp'], TBM8: ['light', 10.6, 'lo tp'], TBM9: ['light', 10.7, 'lo tp'],
  GLID: ['glider', 7.0, 'hi'],
  // Light aircraft, twin engine
  C310: ['lighttwin', 9.7, 'lo'], C414: ['lighttwin', 11.1, 'lo'], PA31: ['lighttwin', 9.9, 'lo'],
  PA34: ['lighttwin', 8.7, 'lo'], PA44: ['lighttwin', 8.4, 'lo T'], DA42: ['lighttwin', 8.6, 'lo T'],
  DA62: ['lighttwin', 9.2, 'lo T'], BE58: ['lighttwin', 9.1, 'lo'],
  // Helicopters
  R22: ['heli', 8.8, ''], R44: ['heli', 11.7, ''], R66: ['heli', 11.8, ''], CLON: ['heli', 4.8, ''],
  EC20: ['heli', 9.7, ''], EC30: ['heli', 12.6, ''], EC35: ['heli', 12.2, ''], EC45: ['heli', 13.6, ''],
  EC55: ['heli', 14.3, ''], EC75: ['heli', 18.1, ''], EC25: ['heli', 19.5, ''], AS50: ['heli', 12.9, ''],
  AS55: ['heli', 12.9, ''], AS65: ['heli', 13.7, ''], A109: ['heli', 13.0, ''], A119: ['heli', 13.0, ''],
  A139: ['heli', 16.7, ''], A169: ['heli', 14.6, ''], A189: ['heli', 17.6, ''], EH10: ['heli', 22.8, ''],
  B06: ['heli', 11.8, ''], B407: ['heli', 12.7, ''], B412: ['heli', 17.1, ''], B429: ['heli', 13.1, ''],
  S76: ['heli', 16.0, ''], S92: ['heli', 20.9, ''], H60: ['heli', 19.8, ''], H47: ['heli2', 30.1, ''],
};
