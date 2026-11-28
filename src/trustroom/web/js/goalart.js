// The picture of a goal follows what the goal is: a cruise gets a ship, a hot-air balloon a balloon, a house the house
// that fills up, a trip a plane on its flight path. Found from the goal's own name (German and English, also inside
// compound words: "Heissluftballon", "Ferienhaus", "Skiferien"); without a match, the kind the customer chose.
//
// One style for all: filled shapes on a 24×24 grid in the goal's accent colour, white for windows and details.

const svg = (inner, w = 38) => `<svg viewBox="0 0 24 24" width="${w}" height="${w}" fill="currentColor" aria-hidden="true">${inner}</svg>`;
const W = 'fill="#fff"';

export const ICONS = {
  car: '<svg viewBox="0 0 160 60" width="96" height="36" aria-hidden="true"><ellipse cx="80" cy="55" rx="70" ry="3" fill="currentColor" opacity=".12"/><path d="M10 44L12 36Q14 31 22 29.5L44 25.5Q60 13.5 82 12.5L96 13Q108 14.5 120 24L140 28Q150 30.5 151 38L151 43.5Q151 46 148.5 46L131 46A13 13 0 0 0 105 46L55 46A13 13 0 0 0 29 46L12.5 46Q10 46 10 44Z" fill="currentColor"/><path d="M50 26.5Q63 16.5 82 15.8L95 16.3Q104 17.3 113.5 25.5Z" fill="#fff" opacity=".55"/><path d="M85 16L87 25.8" stroke="currentColor" stroke-width="2.4"/><path d="M140 31.5L148 33.5" stroke="#fff" stroke-width="2" stroke-linecap="round" opacity=".8"/><path d="M14 34.5L19 33.6" stroke="#fff" stroke-width="2" stroke-linecap="round" opacity=".45"/><circle cx="42" cy="46" r="9.5" fill="#1b2328"/><circle cx="42" cy="46" r="4.2" fill="none" stroke="#d7dadc" stroke-width="2"/><circle cx="118" cy="46" r="9.5" fill="#1b2328"/><circle cx="118" cy="46" r="4.2" fill="none" stroke="#d7dadc" stroke-width="2"/></svg>',
  balloon: svg(`<path d="M12 1.8C7.5 1.8 4.4 5.1 4.4 9.3c0 3.4 2.6 6.3 4.8 8.1h5.6c2.2-1.8 4.8-4.7 4.8-8.1 0-4.2-3.1-7.5-7.6-7.5z"/>
    <path d="M12 2c-1.9 2.1-2.8 4.7-2.8 7.4 0 2.9 1 5.7 2.2 8M12 2c1.9 2.1 2.8 4.7 2.8 7.4 0 2.9-1 5.7-2.2 8" fill="none" stroke="#fff" stroke-width=".9" opacity=".55"/>
    <path d="M9.4 17.4l.9 2.2M14.6 17.4l-.9 2.2" stroke="currentColor" stroke-width="1"/><rect x="9.6" y="19.4" width="4.8" height="3" rx=".6"/>`),
  ship: svg(`<rect x="12.8" y="3.4" width="2.3" height="3.4" rx=".5"/><rect x="7.6" y="6.4" width="8.8" height="3.8" rx=".8"/>
    <rect x="4.8" y="9.8" width="14.4" height="5.4" rx="1"/><path d="M1.8 15.2h20.4l-2.6 5a1.6 1.6 0 0 1-1.4.9H5.8a1.6 1.6 0 0 1-1.4-.9z"/>
    <g ${W} opacity=".9"><circle cx="7.6" cy="12.5" r=".85"/><circle cx="10.6" cy="12.5" r=".85"/><circle cx="13.6" cy="12.5" r=".85"/><circle cx="16.6" cy="12.5" r=".85"/></g>`),
  boat: svg(`<path d="M11 2.6v12.2H4.2z"/><path d="M12.6 5.2l5.8 9.6h-5.8z"/><rect x="11" y="2.6" width="1.4" height="13"/>
    <path d="M2.6 16.2h18.8l-2.3 4a1.6 1.6 0 0 1-1.4.8H6.3a1.6 1.6 0 0 1-1.4-.8z"/>`),
  plane: svg(`<path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 00-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/>`),
  beach: svg(`<path d="M11.6 21.5c.3-4.7 1.1-8.6 2.6-11.8l1.3.5c-1.4 3.1-2.1 6.8-2.4 11.3z"/>
    <path d="M14.6 9.6C12.4 6.4 8.4 6 5.6 7.8c3-.4 5.6.6 7.6 2.6zM14.9 9.4c1-3.6 4.4-5.4 7.6-4.6-2.6 1-4.4 2.6-5.7 5zM14.8 9.7c3.4-.8 6.4.9 7.4 3.8-2.1-1.6-4.6-2.3-7.2-1.9zM14.7 9.6c-.2-3-2.2-5.4-5-6.1 1.9 1.4 3 3.4 3.4 5.7z"/>
    <path d="M2 21.5c3-1.7 6.5-2.4 10-2.4s7 .7 10 2.4z"/>`),
  mountain: svg(`<path d="M1.5 20.5l7.3-12 3.9 6.1 2.8-4.1 7 10z"/><path d="M8.8 8.5l2 3.2-1.1-.6-.9.9-.9-.9-1.1.6z" ${W}/>`),
  camper: svg(`<path d="M2 7.6A1.8 1.8 0 0 1 3.8 5.8h11l5.2 5.1v5.3a1.8 1.8 0 0 1-1.8 1.8H3.8A1.8 1.8 0 0 1 2 16.2z"/>
    <g ${W} opacity=".9"><rect x="4" y="8" width="4" height="3" rx=".5"/><rect x="9.5" y="8" width="4" height="3" rx=".5"/><path d="M15.2 8h.4l2.8 2.9h-3.2z"/></g>
    <circle cx="6.5" cy="18.2" r="2.3"/><circle cx="16.5" cy="18.2" r="2.3"/><g ${W}><circle cx="6.5" cy="18.2" r=".9"/><circle cx="16.5" cy="18.2" r=".9"/></g>`),
  motorbike: svg(`<circle cx="5.2" cy="16.6" r="3.4"/><circle cx="18.8" cy="16.6" r="3.4"/><g ${W}><circle cx="5.2" cy="16.6" r="1.3"/><circle cx="18.8" cy="16.6" r="1.3"/></g>
    <path d="M6.2 15.8l3.4-4.3h5.3l1.9-3.6h2.4l-.6-1.6h1.6l1 2.6-1.6.6-2.3 6.3h-2.3l1.5-3.9h-3.4l-3.3 4z"/><rect x="8.6" y="9.4" width="5.4" height="1.7" rx=".8"/>`),
  bike: svg(`<g fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="5.6" cy="16" r="3.8"/><circle cx="18.4" cy="16" r="3.8"/><path d="M5.6 16l4-7.4h6.6L18.4 16M9.6 8.6l3.4 7.4H5.6M16.2 8.6l-1-3h-2.4M8.4 6h3"/></g>`),
  house: svg(`<path d="M12 3l9 8h-3v9h-5v-6h-2v6H6v-9H3z"/>`),
  furniture: svg(`<rect x="5" y="5.6" width="14" height="6.4" rx="2"/><path d="M2.6 10.8a1.8 1.8 0 0 1 3.6 0V13h11.6v-2.2a1.8 1.8 0 0 1 3.6 0v6a1.4 1.4 0 0 1-1.4 1.4H4a1.4 1.4 0 0 1-1.4-1.4z"/>
    <rect x="4.4" y="18" width="1.6" height="2.2" rx=".4"/><rect x="18" y="18" width="1.6" height="2.2" rx=".4"/>`),
  watch: svg(`<path d="M8.6 2h6.8l.8 4.6H7.8zM7.8 17.4h8.4l-.8 4.6H8.6z"/><circle cx="12" cy="12" r="6.6"/><circle cx="12" cy="12" r="4.9" ${W}/>
    <path d="M12 8.6V12l2.3 1.4" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><rect x="18.4" y="11.2" width="1.4" height="1.6" rx=".4"/>`),
  phone: svg(`<rect x="6.4" y="1.8" width="11.2" height="20.4" rx="2.6"/><rect x="7.9" y="4.4" width="8.2" height="14.6" rx="1" ${W} opacity=".92"/>
    <rect x="10.2" y="2.6" width="3.6" height=".9" rx=".45" ${W} opacity=".7"/><circle cx="12" cy="20.5" r=".7" ${W} opacity=".7"/>`),
  laptop: svg(`<rect x="4" y="4" width="16" height="11.4" rx="1.3"/><rect x="5.5" y="5.5" width="13" height="8.4" rx=".5" ${W} opacity=".92"/>
    <path d="M1.8 16.6h20.4l-1.1 2.3a1.6 1.6 0 0 1-1.4.9H4.3a1.6 1.6 0 0 1-1.4-.9z"/>`),
  camera: svg(`<path d="M8 6.8l1.5-2.6h5l1.5 2.6h3.6a2.2 2.2 0 0 1 2.2 2.2v9.4a2.2 2.2 0 0 1-2.2 2.2H4.4a2.2 2.2 0 0 1-2.2-2.2V9a2.2 2.2 0 0 1 2.2-2.2z"/>
    <circle cx="12" cy="13.4" r="4.3" ${W}/><circle cx="12" cy="13.4" r="2.6"/><circle cx="18.2" cy="9.6" r=".8" ${W} opacity=".8"/>`),
  music: svg(`<path d="M9 18.4a3.1 3.1 0 1 1-2.1-2.9V5.2l12-2.4v12.6a3.1 3.1 0 1 1-2.1-2.9V7.2L9 8.8z"/>`),
  gaming: svg(`<path d="M7.2 6.8h9.6a5.2 5.2 0 0 1 5.1 6.1l-.8 4.4a2.6 2.6 0 0 1-4.5 1.3l-2.2-2.5h-5l-2.2 2.5a2.6 2.6 0 0 1-4.5-1.3l-.8-4.4a5.2 5.2 0 0 1 5.1-6.1z"/>
    <g ${W}><rect x="6.4" y="9.4" width="1.6" height="4.6" rx=".4"/><rect x="4.9" y="10.9" width="4.6" height="1.6" rx=".4"/>
    <circle cx="16.4" cy="10.2" r="1"/><circle cx="18.2" cy="12.2" r="1"/></g>`),
  ring: svg(`<circle cx="12" cy="15" r="5.6" fill="none" stroke="currentColor" stroke-width="2.4"/><path d="M8.7 5.6h6.6l2 2.6-5.3 4.6-5.3-4.6z"/>
    <path d="M10.2 5.6l1.8 7.2 1.8-7.2" fill="none" stroke="#fff" stroke-width=".8" opacity=".6"/>`),
  education: svg(`<path d="M12 3.6L1.4 8.8 12 14l10.6-5.2z"/><path d="M5.8 11.3v4c0 1.8 2.8 3.2 6.2 3.2s6.2-1.4 6.2-3.2v-4L12 14.3z"/>
    <path d="M21 9.4v5.2" stroke="currentColor" stroke-width="1.2"/><circle cx="21" cy="15.2" r="1"/>`),
  pet: svg(`<ellipse cx="12" cy="16.4" rx="4.6" ry="4"/><ellipse cx="5.6" cy="11.2" rx="1.9" ry="2.4"/><ellipse cx="18.4" cy="11.2" rx="1.9" ry="2.4"/>
    <ellipse cx="9" cy="6.6" rx="1.9" ry="2.5"/><ellipse cx="15" cy="6.6" rx="1.9" ry="2.5"/>`),
  baby: svg(`<path d="M4 11a8 8 0 0 1 8-8v8z"/><path d="M3.6 11.8h15.2a1 1 0 0 1 1 1.1 7 7 0 0 1-7 6.2H10a6.5 6.5 0 0 1-6.4-6.4z"/>
    <path d="M19.8 12.4l1.5-5.2h1.4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
    <circle cx="7.4" cy="20.6" r="1.8"/><circle cx="16" cy="20.6" r="1.8"/>`),
  food: svg(`<path d="M3.6 10.2C3.6 6.6 7.4 4 12 4s8.4 2.6 8.4 6.2z"/><g ${W} opacity=".75"><circle cx="9" cy="7" r=".55"/><circle cx="12.2" cy="6.1" r=".55"/><circle cx="15" cy="7.4" r=".55"/></g>
    <path d="M3 11.7h18c0 .9-.9 1.4-1.8 1.4-.9 0-1.4-.6-2.3-.6s-1.4.6-2.3.6-1.4-.6-2.3-.6-1.4.6-2.3.6-1.4-.6-2.3-.6-1.4.6-2.3.6-1.8-.5-1.8-1.4z"/>
    <rect x="3.4" y="13.6" width="17.2" height="2.6" rx="1.3"/><path d="M3.8 17.4h16.4v.8a2.8 2.8 0 0 1-2.8 2.8H6.6a2.8 2.8 0 0 1-2.8-2.8z"/>`),
  gift: svg(`<rect x="3" y="8.4" width="18" height="4" rx=".8"/><path d="M4.4 12.4h15.2v7.8a1.2 1.2 0 0 1-1.2 1.2H5.6a1.2 1.2 0 0 1-1.2-1.2z"/>
    <rect x="11" y="8.4" width="2" height="13" ${W} opacity=".85"/><path d="M12 8.2C10.4 4.4 6.2 4.2 6.6 6.6c.3 1.6 3.4 1.8 5.4 1.6zM12 8.2c1.6-3.8 5.8-4 5.4-1.6-.3 1.6-3.4 1.8-5.4 1.6z"/>`),
  piggy: svg(`<path d="M18.4 9.2l2.4-1.4-.4 3.2c.8.8 1.2 1.7 1.3 2.6H23v3h-1.7c-.6 1.2-1.6 2.2-2.9 2.9V22h-3v-1.9h-4.8V22h-3v-2.4C4.8 18.4 3.4 16.4 3.4 14c0-3.7 3.9-6.6 8.6-6.6 2.6 0 4.9.7 6.4 1.8z"/>
    <circle cx="17.6" cy="12.4" r=".9" ${W}/><rect x="9.4" y="5.2" width="5" height="1.5" rx=".75"/><path d="M3.6 12.6C2.4 12.4 1.6 11.4 1.8 10" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/>`),
  star: svg(`<path d="M12 2l3 7 7 .6-5.3 4.6 1.6 7L12 17.5 5.7 21.2l1.6-7L2 9.6 9 9z"/>`),
};

// Accents from the four goal families of the page's palette, so a goal never clashes with the rest.
const VEHICLE = "#3E5A72", TRAVEL = "#4B7590", HOME = "#1F5C55", THING = "#A86F24";

// [key, words (regex, matched anywhere in the name, so compound words work), accent, label, how progress is drawn]
// Order matters: the more specific first ("Skiferien" is skiing, "Ferienhaus" a house, "Hausboot" a boat).
const KINDS = [
  ["balloon", "ballon|balloon|ballonfahrt", TRAVEL, "Your balloon ride", "road"],
  ["ship", "kreuzfahrt|cruise|schiff|\\bship|fähre|faehre|ferry|flussfahrt|hurtigruten", TRAVEL, "Your cruise", "road"],
  ["boat", "boot\\b|boote|segel|yacht|jacht|\\bboat|kajak|kanu|sailing|sup\\b|paddleboard", TRAVEL, "Your boat", "road"],
  ["camper", "camper|wohnmobil|wohnwagen|\\bvan\\b|vanlife|zelt|camping|caravan|\\btent\\b", VEHICLE, "Your camper", "road"],
  ["mountain", "\\bski|snowboard|berg|alpen|wander|hiking|trekking|mountain|klettern|everest|kilimandscharo", TRAVEL, "Your mountains", "road"],
  ["beach", "strand|malediven|maldives|karibik|caribbean|insel|bali|hawaii|mauritius|seychellen|beach|badeferien", TRAVEL, "Your beach", "road"],
  ["motorbike", "motorrad|motorbike|motorcycle|roller\\b|vespa|scooter|moped|harley|ducati|kawasaki|töff|toeff|mofa", VEHICLE, "Your motorbike", "road"],
  ["bike", "velo|fahrrad|e-bike|ebike|\\bbike|bicycle|rennrad|mountainbike|bmx|trottinett", VEHICLE, "Your bike", "road"],
  ["house", "haus|häus|villa|loft|penthouse|bungalow|eigenheim|wohnung|\\bheim\\b|\\bhome\\b|house|apartment|\\bflat\\b|chalet|immobilie|eigentum|umbau|renovation|anbau|garten", HOME, "Your home", "house"],
  ["furniture", "sofa|couch|möbel|moebel|küche|kueche|kitchen|\\bbett\\b|einrichtung|furniture|matratze", HOME, "Your furniture", "road"],
  ["ring", "hochzeit|\\bring\\b|verlobung|ehering|wedding|heirat|engagement", THING, "Your wedding", "road"],
  ["education", "studium|ausbildung|weiterbildung|\\bmaster|bachelor|\\bmba\\b|kurs\\b|\\buni\\b|universität|hochschule|diplom|degree|course|studies|tuition|sprachschule|sprachaufenthalt", THING, "Your education", "road"],
  ["plane", "reise|\\breisen|ferien|urlaub|flug|flight|\\btrip\\b|travel|holiday|vacation|journey|weltreise|rundreise|städtetrip|interrail|backpack|flitterwochen|honeymoon|japan|thailand|amerika|\\busa\\b|new york|australien|australia|kanada|canada|island|neuseeland|safari", TRAVEL, "Your trip", "flight"],
  ["baby", "\\bbaby|kinderwagen|geburt|nachwuchs|stroller|newborn", HOME, "Your baby", "road"],
  ["car", "\\bauto|\\bcar\\b|\\bcars\\b|tesla|porsche|\\bbmw|audi|mercedes|\\bvw\\b|volkswagen|toyota|skoda|volvo|\\bmini\\b|cabrio|panamera|macan|cayenne|\\b911\\b|model [3ysx]|lamborghini|aventador|ferrari|fiat|\\bford|opel|renault|peugeot|\\bseat\\b|cupra|hyundai|\\bkia\\b|mazda|nissan|honda|subaru|jeep|land ?rover|range ?rover|maserati|bentley|rolls|mclaren|sportwagen|oldtimer|\\bsuv\\b|fahrzeug|wagen|occasion", VEHICLE, "Your car", "road"],
  ["watch", "\\buhr|armbanduhr|rolex|omega|swatch|patek|tag heuer|breitling|\\bwatch|smartwatch|audemars|chronograph", THING, "Your watch", "road"],
  ["phone", "iphone|handy|smartphone|samsung|galaxy|pixel|\\bphone", THING, "Your phone", "road"],
  ["laptop", "laptop|macbook|notebook|computer|\\bpc\\b|ipad|tablet|imac|rechner", THING, "Your computer", "road"],
  ["camera", "kamera|camera|fotoapparat|objektiv|drohne|drone|gopro|leica|spiegelreflex", THING, "Your camera", "road"],
  ["music", "gitarre|guitar|klavier|piano|flügel|schlagzeug|drums|geige|violin|instrument|saxophon|synth|keyboard|musik|music|konzert", THING, "Your music", "road"],
  ["gaming", "playstation|\\bps[45]\\b|xbox|nintendo|\\bswitch\\b|konsole|console|gaming|steam deck", THING, "Your console", "road"],
  ["pet", "\\bhund|welpe|katze|kätzchen|pferd|haustier|\\bdog|puppy|\\bcat\\b|kitten|horse|\\bpet\\b|aquarium", THING, "Your pet", "road"],
  ["food", "bigmac|big mac|burger|\\bessen|pizza|restaurant|dinner|sushi|\\bfood|mcdonald|steak|döner|doener|raclette|fondue", THING, "Your treat", "road"],
  ["gift", "geschenk|\\bgift|present\\b|überraschung", THING, "Your gift", "road"],
  ["piggy", "notgroschen|notreserve|reserve|notfall|rücklage|ruecklage|emergency|sparpolster|polster|puffer|rainy day", HOME, "Your safety cushion", "road"],
];
const COMPILED = KINDS.map(([key, words, accent, label, visual]) => ({ key, re: new RegExp(words, "i"), accent, label, visual }));

// The four kinds the customer can choose in the goal editor, as a fallback when the name says nothing.
const BY_KIND = { car: "car", trip: "plane", home: "house", other: "star" };

/** The look of a goal: {key, art, accent, label, visual: "road" | "house" | "flight" | "ring"}. */
export function goalLook(goal) {
  const name = String(goal?.name || "");
  const hit = COMPILED.find((k) => k.re.test(name));
  if (hit) return { key: hit.key, art: ICONS[hit.key], accent: hit.accent, label: hit.label, visual: hit.visual };
  const key = BY_KIND[goal?.kind] || "star";
  const base = COMPILED.find((k) => k.key === key);
  return base ? { key, art: ICONS[key], accent: base.accent, label: base.label, visual: base.visual }
    : { key: "star", art: ICONS.star, accent: THING, label: "Your goal", visual: "ring" };
}
