// The catalogue: every piece placed on two axes, so the set can be seen (and grown) as a grid, not per customer.
// Topic (what it is about) × complexity: simple → balanced → detailed → advanced → expert.
// Dashboard modules adapt to every view; they are placed where they fit best. Used by the gallery (/gallery);
// the server keeps the same level per piece (app/pieces.py) to offer advanced/expert pieces only to customers
// who chose the detailed view.

export const TOPICS = [
  ["status", "Status & alerts"],
  ["month", "This month & income"],
  ["spending", "Spending"],
  ["cushion", "Safety cushion & saving"],
  ["goal", "Goals (car, trip, home)"],
  ["forecast", "Forecasts (extrapolation)"],
  ["years", "Years & wealth"],
  ["invest", "Investments"],
  ["loans", "Loans & mortgage"],
  ["help", "Help"],
];
export const LEVELS = ["simple", "balanced", "detailed", "advanced", "expert"];

export const CATALOG = {
  traffic_light: ["status", "simple"], alert_box: ["status", "simple"], status: ["status", "balanced"], actions: ["status", "balanced"], kpis: ["status", "detailed"], alert_log: ["status", "detailed"],
  payday_countdown: ["month", "simple"], income_check: ["month", "simple"], money_left: ["month", "simple"], upcoming: ["month", "balanced"], income_trend: ["month", "balanced"], bills_calendar: ["month", "detailed"],
  top_spend: ["spending", "simple"], spending: ["spending", "balanced"], fixed_costs: ["spending", "balanced"], cashflow: ["spending", "balanced"], category_trend: ["spending", "detailed"],
  category_share: ["spending", "advanced"], cashflow_waterfall: ["spending", "advanced"], spending_heatmap: ["spending", "expert"],
  cushion_months: ["cushion", "simple"], goals: ["cushion", "balanced"], savings_rate: ["cushion", "advanced"],
  goal_ring: ["goal", "simple"], dream: ["goal", "balanced"], goal_pace: ["goal", "balanced"], shared_pot: ["goal", "balanced"], goal_milestones: ["goal", "detailed"],
  month_end: ["forecast", "simple"], balance_forecast: ["forecast", "balanced"], wealth_forecast: ["forecast", "advanced"],
  year_summary: ["years", "simple"], wealth_mix: ["years", "balanced"], networth: ["years", "detailed"], yearly: ["years", "detailed"], year_compare: ["years", "detailed"],
  invest_simple: ["invest", "simple"], depot_split: ["invest", "balanced"], performance: ["invest", "detailed"], allocation: ["invest", "detailed"], contrib_area: ["invest", "advanced"], drawdown: ["invest", "expert"],
  loan_simple: ["loans", "simple"], mortgage: ["loans", "balanced"], loan_maturity: ["loans", "detailed"], rate_sensitivity: ["loans", "expert"],
  support: ["help", "simple"],
};
