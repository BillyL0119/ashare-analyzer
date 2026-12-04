// How candle charts are drawn, shared by the K-line view of a stock page (KLineView.jsx) and the K-line
// training page (train/TrainChart.jsx), so the two charts read the same.

// The long averages are the ones a reader follows across the whole chart, so they are drawn a little heavier.
export const LINE_WIDTH = { 5: 1.25, 10: 1.25, 20: 1.25, 50: 1.5, 200: 1.75 }

// Decimals for a price on an axis or in a readout: none from 1,000 up, three under 5.
export const priceDigits = (v) => (Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 5 || v === 0 ? 2 : 3)
