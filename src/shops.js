// 🛒 Ordering the shopping list from a grocery app. None of them lets another app fill your cart, so each item opens that
// store's own search for it (in its app, if the phone has it, or on its website), and you add it to your cart there.
// Only the item's name goes to the store, and only when you tap: just as if you had typed it in their search box.
// If a store changes its search address, fix it here.
const q = text => encodeURIComponent(text);

export const SHOPS = [
  { id: 'blinkit', name: 'Blinkit', search: text => `https://blinkit.com/s/?q=${q(text)}` },
  { id: 'zepto', name: 'Zepto', search: text => `https://www.zepto.com/search?query=${q(text)}` },
  { id: 'bigbasket', name: 'BigBasket', search: text => `https://www.bigbasket.com/ps/?q=${q(text)}` },
];

export const shopById = id => SHOPS.find(s => s.id === id) || null;
