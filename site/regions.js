// Regions: the calendar's ~80 areas grouped into ten, for the email signup
// (index.html) and the newsletter builder (newsletter.html). 2026-12-11.
// An area missing here falls into "elsewhere": add it to the right region
// (scraper/tests/test_regions.py lists unmapped areas from the live data).
(function (root) {
  const REGIONS = [
    { id: "duluth", name: "Duluth–Superior", areas: [
      "Duluth", "Superior", "Hermantown", "Proctor", "Esko", "Douglas County", "Culver",
      "Floodwood", "Meadowlands", "Solon Springs"] },
    { id: "north-shore", name: "North Shore & Cook County", areas: [
      "Two Harbors", "Silver Bay", "Finland", "Grand Marais", "Cook County", "North Shore",
      "Lutsen", "Tofte", "Schroeder", "Grand Portage"] },
    { id: "iron-range", name: "Iron Range", areas: [
      "Iron Range", "Hibbing", "Chisholm", "Virginia", "Mountain Iron", "Aurora", "Hoyt Lakes",
      "Eveleth", "Gilbert", "Iron", "Biwabik", "Buhl"] },
    { id: "ely", name: "Ely & Lake Vermilion", areas: [
      "Ely", "Babbitt", "Tower", "Cook", "Orr"] },
    { id: "grand-rapids", name: "Grand Rapids & Aitkin", areas: [
      "Grand Rapids", "Deer River", "Coleraine", "Bigfork", "Remer", "Hill City", "Aitkin",
      "McGregor", "Nashwauk"] },
    { id: "border", name: "International Falls & Border", areas: [
      "International Falls", "Littlefork", "Koochiching County"] },
    { id: "carlton-pine", name: "Cloquet, Carlton & Pine counties", areas: [
      "Cloquet", "Carlton County", "Cromwell", "Barnum", "Moose Lake", "Willow River",
      "Pine City", "Pine County", "Finlayson", "Hinckley", "Rush City", "Sandstone", "Askov"] },
    { id: "bayfield-ashland", name: "Bayfield & Ashland", areas: [
      "Bayfield", "Bayfield County", "Ashland", "Washburn", "Port Wing", "Drummond", "Mellen",
      "Marengo", "Butternut", "Red Cliff"] },
    { id: "hayward-spooner", name: "Hayward, Spooner & Northwoods", areas: [
      "Hayward", "Cable/Hayward", "Cable", "Sawyer County", "Winter", "Spooner", "Shell Lake",
      "Washburn County", "Minong", "Birchwood", "Siren", "Burnett County"] },
    { id: "ironwood", name: "Ironwood & Hurley", areas: [
      "Ironwood", "Hurley", "Mercer", "Bessemer", "Wakefield", "Montreal"] },
  ];
  const BY_AREA = new Map();
  for (const r of REGIONS) for (const a of r.areas) BY_AREA.set(a.toLowerCase(), r.id);
  const api = {
    REGIONS,
    regionOf(area) { return BY_AREA.get(String(area || "").toLowerCase()) || "elsewhere"; },
    name(id) { const r = REGIONS.find((x) => x.id === id); return r ? r.name : "Elsewhere in the region"; },
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Regions = api;
})(typeof window !== "undefined" ? window : globalThis);
