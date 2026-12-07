// Airline colours for the side-profile drawing, keyed by ICAO airline code:
// [tail fin colour, accent colour for the cheatline and lettering].
// Simplified brand colours, not real liveries: many are from Simple Icons'
// brand data (CC0, https://github.com/simple-icons/simple-icons), the rest
// picked by hand. Airline names, logos and colours belong to their owners and
// are used only to identify the carrier. Airlines not listed get the neutral
// house livery; leaving one out is better than guessing its colours.
// templates/index.html includes this file into its main script.
const AIRLINE_COLORS = {
  // Europe
  BAW: ['#2E5C99', '#C8102E'], DLH: ['#05164D', '#F9BA00'], AFR: ['#002157', '#E1000F'],
  KLM: ['#00A1DE', '#00A1DE'], IBE: ['#D7192D', '#F9B000'], EZY: ['#FF6600', '#FF6600'],
  RYR: ['#073590', '#F1C933'], WZZ: ['#C6007E', '#C6007E'], VIR: ['#DA0530', '#DA0530'],
  SWR: ['#E2001A', '#E2001A'], AUA: ['#E30613', '#E30613'], BEL: ['#002B5C', '#E2001A'],
  FIN: ['#0B1560', '#0B1560'], LOT: ['#11397E', '#11397E'], NOZ: ['#D81939', '#D81939'],
  NAX: ['#D81939', '#D81939'], EIN: ['#00857C', '#00857C'], ICE: ['#003C71', '#F1B434'],
  VLG: ['#FFCB05', '#58595B'], EWG: ['#A3195B', '#A3195B'], EXS: ['#E30613', '#E30613'],
  TAP: ['#00843D', '#E2001A'], AEE: ['#004B87', '#00AEEF'], TRA: ['#00D66C', '#00D66C'],
  AFL: ['#02458D', '#E4002B'], THY: ['#C70A0C', '#C70A0C'], PGT: ['#FDC43E', '#E2001A'],
  // Middle East and Africa
  UAE: ['#D71921', '#D71921'], QTR: ['#5C0D34', '#5C0D34'], ETD: ['#BD8B13', '#BD8B13'],
  SVA: ['#026938', '#026938'], FDB: ['#003A70', '#F26722'], ELY: ['#0F2D69', '#0F2D69'],
  ETH: ['#648B1A', '#F9D616'], RAM: ['#C8102E', '#C8102E'],
  // Asia and Oceania
  CPA: ['#006564', '#006564'], SIA: ['#00266B', '#F99F1C'], ANA: ['#13448F', '#13448F'],
  JAL: ['#C00000', '#C00000'], KAL: ['#00A0E2', '#0064D2'], EVA: ['#00694B', '#F7A600'],
  CCA: ['#E30E17', '#E30E17'], CES: ['#1A2477', '#C8102E'], CSN: ['#008BCB', '#D7000F'],
  AIC: ['#DA0E29', '#DA0E29'], IGO: ['#09009B', '#09009B'], AXM: ['#FF0000', '#FF0000'],
  MAS: ['#0E2C66', '#CC0000'], THA: ['#5B2C83', '#D1007A'], GIA: ['#0089B6', '#0089B6'],
  TGW: ['#FFD100', '#333333'], QFA: ['#E40000', '#E40000'], JST: ['#FF5115', '#FF5115'],
  ANZ: ['#111111', '#111111'],
  // Americas
  AAL: ['#0078D2', '#C30019'], DAL: ['#003366', '#C8102E'], UAL: ['#002244', '#005DAA'],
  SWA: ['#304CB2', '#E0001B'], JBU: ['#001E59', '#0033A0'], ASA: ['#01426A', '#00A0DE'],
  HAL: ['#4F2D7F', '#4F2D7F'], NKS: ['#FFEC00', '#222222'], ACA: ['#231F20', '#F01428'],
  WJA: ['#00A1AF', '#00A1AF'], AMX: ['#0B2343', '#0B2343'], CMP: ['#0032A0', '#0032A0'],
  AVA: ['#FF0000', '#FF0000'], LAN: ['#1B0088', '#E8114B'], GLO: ['#FF5A00', '#FF5A00'],
  AZU: ['#0055A5', '#0055A5'],
  // Cargo
  FDX: ['#4D148C', '#FF6600'], UPS: ['#351C15', '#FFB500'], DHK: ['#FFCC00', '#D40511'],
  BCS: ['#FFCC00', '#D40511'],
};

// Sub-brands and subsidiaries that fly in the parent airline's colours.
const AIRLINE_COLOR_ALIASES = {
  SHT: 'BAW', CFE: 'BAW', EFW: 'BAW',          // BA Shuttle, BA CityFlyer, BA Euroflyer
  CLH: 'DLH', DLA: 'DLH',                       // Lufthansa CityLine, Air Dolomiti
  EJU: 'EZY', EZS: 'EZY',                       // easyJet Europe, easyJet Switzerland
  RUK: 'RYR', RYS: 'RYR', MAY: 'RYR',           // Ryanair UK, Buzz, Malta Air
  WUK: 'WZZ', WAZ: 'WZZ', WMT: 'WZZ',           // Wizz Air UK, Abu Dhabi, Malta
  KLC: 'KLM',                                   // KLM Cityhopper
  QLK: 'QFA', QJE: 'QFA',                       // QantasLink
  SKW: null,                                    // SkyWest flies several brands: leave neutral
};

// Operators that fly mostly freighters: drawn without cabin windows.
const CARGO_OPERATORS = new Set([
  'FDX', 'UPS', 'DHK', 'BCS', 'GTI', 'CLX', 'BOX', 'ABW', 'CKS', 'ABX', 'ATN', 'PAC',
  'NCA', 'GEC', 'CAO', 'CKK', 'MPH', 'AJT', 'WGN', 'SQC', 'CLU', 'TAY', 'NPT',
]);
