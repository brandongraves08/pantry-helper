import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import App from '../App';

const STORAGE_KEY = 'pantry-helper-emergency-plan-v1';
const PET_STORAGE_KEY = 'pantry-helper-emergency-pet-supplies-v1';

function renderPlan() {
  window.history.replaceState({}, '', '/emergency-plan');
  return render(<MemoryRouter initialEntries={['/emergency-plan']}><App /></MemoryRouter>);
}

describe('Emergency Plan', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });

  it('shows the separate emergency plan with all checklist items initially unchecked and without inventory writes', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch');
    renderPlan();
    expect(screen.getByRole('heading', { name: /90-day emergency food supply plan/i })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Emergency Plan' }).getAttribute('href')).toBe('/emergency-plan');
    const boxes = screen.getAllByRole('checkbox');
    expect(boxes.length).toBeGreaterThan(10);
    expect(boxes.every((box) => !box.checked)).toBe(true);
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(localStorage.getItem('token')).toBeNull();
    expect(localStorage.getItem(STORAGE_KEY)).toBe('[]');
    expect(Object.keys(localStorage)).toEqual([STORAGE_KEY]);
    expect(document.body.textContent).toContain('These targets are not current pantry stock.');
  });

  it('keeps the desktop navigation and page in a horizontal app layout', () => {
    renderPlan();
    const root = screen.getByRole('main').parentElement.parentElement;
    expect(root.className.split(/\s+/)).toContain('lg:flex');
  });

  it('persists a selected checklist item across a page reload', async () => {
    const user = userEvent.setup();
    const { unmount } = renderPlan();
    const target = screen.getByRole('checkbox', { name: /long-grain white rice or basmati/i });
    await user.click(target);
    expect(target.checked).toBe(true);
    expect(screen.getByText('Checklist progress').parentElement.textContent).toContain('1 item complete');
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    expect(saved).toContain('food-rice');
    unmount();
    renderPlan();
    expect(screen.getByRole('checkbox', { name: /long-grain white rice or basmati/i }).checked).toBe(true);
    expect(screen.getAllByRole('checkbox').filter((box) => box.checked)).toHaveLength(1);
  });

  it('falls back to unchecked when saved JSON is malformed', () => {
    localStorage.setItem(STORAGE_KEY, '{bad json');
    renderPlan();
    expect(screen.getAllByRole('checkbox').every((box) => !box.checked)).toBe(true);
  });

  it('ignores stale and unknown saved checkbox IDs', () => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(['food-rice', 'unknown-id', null]));
    renderPlan();
    expect(screen.getByRole('checkbox', { name: /long-grain white rice or basmati/i }).checked).toBe(true);
    expect(screen.getAllByRole('checkbox').filter((box) => box.checked)).toHaveLength(1);
  });

  it('preserves dietary exclusions in assumptions without reintroducing excluded foods in the meal rotation', () => {
    renderPlan();
    const assumptions = screen.getByRole('heading', { name: /planning assumptions & dietary exclusions/i }).closest('section').textContent.toLowerCase();
    const rotationSection = screen.getByRole('heading', { name: /sample weekly meal rotation/i }).closest('section');
    const rotation = rotationSection.textContent.toLowerCase();
    for (const excluded of ['lentils', 'jasmine rice', 'chicken', 'turkey', 'milk-free', 'egg-free']) expect(assumptions).toContain(excluded);
    const mealsByDay = {
      Monday: ['Oatmeal with dried fruit', 'Peanut butter, crackers, and canned fruit', 'Beef and bean chili over rice'],
      Tuesday: ['Peanut butter on skillet flatbread', 'Salmon, crackers, and fruit', 'Pasta with tomato sauce and canned beef'],
      Wednesday: ['Cinnamon oatmeal with nuts', 'Pinto bean and tomato salad with crackers', 'Black bean and rice burrito bowls with corn'],
      Thursday: ['Cereal with shelf-stable oat beverage', 'Peanut butter, crackers, and dried fruit', 'Canned salmon with mashed potatoes and green beans'],
      Friday: ['Peanut butter, canned fruit, and crackers', 'Mashed bean flatbread', 'Bean and vegetable soup with flatbread'],
      Saturday: ['Oatmeal with nuts and raisins', 'Sardines, crackers, and canned fruit', 'Pork and vegetable rice skillet'],
      Sunday: ['Milk- and egg-free skillet pancakes', 'Bean and corn salad with crackers', 'Pasta with vegetables and tomato sauce'],
    };
    const dayArticles = [...rotationSection.querySelectorAll('article')];
    expect(dayArticles).toHaveLength(7);
    for (const [day, meals] of Object.entries(mealsByDay)) {
      const article = dayArticles.find((node) => node.querySelector('h3')?.textContent === day);
      expect(article, `rotation contains ${day}`).toBeTruthy();
      const renderedMeals = [...article.querySelectorAll('dd')].map((node) => node.textContent);
      expect(renderedMeals).toEqual(meals);
      const mealText = renderedMeals.join(' ').replace(/milk- and egg-free/gi, '');
      for (const excluded of [/\blentils\b/i, /\bjasmine rice\b/i, /\bchicken\b/i, /\bturkey\b/i, /\bmilk\b/i, /\beggs?\b/i]) {
        expect(mealText).not.toMatch(excluded);
      }
    }
  });

  it('renders the household planning basis and estimated 90-day target', () => {
    renderPlan();
    const text = document.body.textContent;
    expect(text).toContain('Family of four');
    expect(text).toContain('360 person-days');
    expect(text).toContain('2,000 calories per person per day');
    expect(text).toContain('8,000 calories per household day');
    expect(text).toContain('90 days');
    expect(text).toContain('720,000 calories for 90 days');
    expect(text).toContain('720,000 kcal');
    expect(text).toContain('771,500 kcal');
    expect(text).toContain('About 96 household days');
    expect(text).toContain('package sizes and calorie densities are estimates');
    expect(text).toContain('Estimated food total');
    expect(text).toContain('food and calorie quantities are estimates to confirm against package labels');
    expect(text).toContain('These targets are not current pantry stock.');
    expect(text).toContain('Adjust for actual ages, appetites, activity, and dietary needs before buying in bulk.');
    for (const calories of ['165,000 kcal', '59,500 kcal', '64,000 kcal', '48,000 kcal', '60,000 kcal', '76,800 kcal', '63,600 kcal', '43,200 kcal', '20,800 kcal', '38,000 kcal', '33,000 kcal', '15,600 kcal', '15,120 kcal', '9,600 kcal', '17,280 kcal', '14,400 kcal', '19,200 kcal', '8,400 kcal']) expect(text).toContain(calories);
  });

  it('binds each food inventory item to its household target and kcal value', () => {
    renderPlan();
    const inventory = screen.getByRole('heading', { name: /90-day inventory targets/i }).closest('section');
    const rows = [
      ['Long-grain white rice or basmati', '100 lb dry', '165,000 kcal'],
      ['Rolled or quick oats', '35 lb dry', '59,500 kcal'],
      ['Egg-free dry pasta', '40 lb', '64,000 kcal'],
      ['All-purpose flour or plain masa harina', '30 lb', '48,000 kcal'],
      ['Dry pinto and black beans', '40 lb', '60,000 kcal'],
      ['Neutral cooking oil', '5 gal total in smaller bottles', '76,800 kcal'],
      ['Peanut butter or tolerated seed butter', '24 × 16 oz', '63,600 kcal'],
      ['Tolerated nuts or seeds', '16 lb', '43,200 kcal'],
      ['Raisins or other dried fruit', '16 lb', '20,800 kcal'],
      ['Milk- and egg-free crackers', '20 lb', '38,000 kcal'],
      ['Ready-to-eat canned beans', '100 × 15 oz', '33,000 kcal'],
      ['Canned beef and pork', '60 × 12 oz', '15,600 kcal'],
      ['Canned salmon, sardines, or other tolerated fish', '84 × 5 oz', '15,120 kcal'],
      ['Canned vegetables, diced tomatoes, and plain tomato sauce', '96 × 14–15 oz', '9,600 kcal'],
      ['Canned fruit', '72 × 14–15 oz', '17,280 kcal'],
      ['Shelf-stable fortified oat or soy beverage, as tolerated', '36 × 32 fl oz', '14,400 kcal'],
      ['Milk- and egg-free ready-to-eat cereal', '12 × 16 oz', '19,200 kcal'],
      ['Plain instant potato flakes', '24 × 4 oz', '8,400 kcal'],
      ['Iodized salt, baking powder, spices, vinegar, and verified vegetable or beef bouillon', '1 working supply and 1 backup per staple seasoning', '—'],
    ];
    for (const [item, target, calories] of rows) {
      const row = screen.getByText(item, { exact: true }).closest('label');
      expect(inventory).toContainElement(row);
      expect(row.textContent).toContain(target);
      expect(row.textContent).toContain(calories);
    }
  });

  it('renders distinct package-calorie, stock-subtraction, tally, and nutrition checks', () => {
    renderPlan();
    const assumptions = screen.getByRole('heading', { name: /planning assumptions & dietary exclusions/i }).closest('section').textContent;
    expect(assumptions).toContain('Original budget placeholders: $750 economy, $1,500 balanced, $2,500 for more variety and convenience, and $4,000 premium.');
    expect(assumptions).toContain('track water containers, shelving, and fuel separately');

    const inventory = screen.getByRole('heading', { name: /90-day inventory targets/i }).closest('section').textContent;
    expect(inventory).toContain('packages × servings per package × calories per serving');
    expect(inventory).toContain('Log calories separately for foods requiring heat and foods served straight from the package');
    expect(inventory).toContain('Subtract usable food already on hand from each shopping target. Write the actual package calories and best-by dates on the inventory.');
    expect(inventory).toContain('The estimate leaves about 51,500 kcal of margin.');
    expect(inventory).toContain('Confirm weekly portions provide enough protein, varied fruit and vegetables, and reliable calcium and vitamin D sources');
    expect(inventory).toContain('check actual labels for fortification');
  });

  it('renders practical meal and ongoing stock-rotation guidance', () => {
    renderPlan();
    const rotation = screen.getByRole('heading', { name: /sample weekly meal rotation/i }).closest('section').textContent;
    expect(rotation).toContain('Make flatbread from flour or masa, water, oil, and salt.');
    expect(rotation).toContain('Use small packages or serve the full package at a meal when refrigeration is unavailable.');
    expect(rotation).toContain('Use nuts, dried fruit, crackers, or canned fruit for snacks');
    expect(rotation).toContain('add oil, rice, beans, or peanut butter to meals as needed to meet portions');
    expect(rotation).toContain('Without safe cooking, use the no-cook bin');
    expect(rotation).toContain('ready-to-eat canned beans and vegetables at dinner');

    const maintenance = screen.getByRole('heading', { name: /four phases to 90 days/i }).closest('section').textContent;
    expect(maintenance).toContain('Monthly, move the oldest packages forward and replace what the family used.');
    expect(maintenance).toContain('After each practice week or outage, update quantities from actual consumption and refresh used stock.');
  });

  it('renders the complete 14-day no-cook allocation and both target and estimate', () => {
    renderPlan();
    const reserve = screen.getByText(/Set aside 112,000 kcal/i).closest('label').textContent;
    for (const item of [
      '16 jars peanut butter', '11 lb crackers', '8 lb nuts or seeds', '6 lb dried fruit',
      '30 cans beans', '24 cans fish', '20 cans fruit', '20 cans vegetables',
    ]) expect(reserve).toContain(item);
    expect(reserve).toContain('112,000 kcal');
    expect(reserve).toContain('113,720 kcal');
    expect(reserve).toContain('14 household-day portions');
  });

  it('renders all cumulative phase labels and their exact totals', () => {
    renderPlan();
    const phaseSection = screen.getByRole('heading', { name: /four phases to 90 days/i }).closest('section');
    for (const [label, total] of [
      ['1 · 14 days', '112,000 kcal'], ['2 · 30 days', '240,000 kcal'],
      ['3 · 60 days', '480,000 kcal'], ['4 · 90 days', '720,000 kcal'],
    ]) {
      const phase = screen.getByRole('checkbox', { name: (name) => name.includes(label) }).closest('label');
      expect(phaseSection).toContainElement(phase);
      expect(phase.textContent).toContain(label);
      expect(phase.textContent).toContain(total);
    }
    for (const [label, action] of [
      ['1 · 14 days', 'Build the ready-to-eat tier first. Buy a manual can opener and work from 12 to 56 gal of stored water.'],
      ['2 · 30 days', 'Add rice, pasta, dry beans, oil, canned vegetables, and fortified plant beverage. Set up indoor shelving, label dry goods, and document water refill options.'],
      ['3 · 60 days', 'Add protein variety, canned fruit and vegetables, and the next round of staples. Run a pantry-only week and measure portions, fuel, and water use.'],
      ['4 · 90 days', 'Close gaps using package calories. Verify the 14-day no-cook reserve, water replenishment, and outdoor cooking setup. Schedule inventory and water checks.'],
    ]) {
      const phase = screen.getByRole('checkbox', { name: (name) => name.includes(label) }).closest('label');
      expect(phase.textContent).toContain(action);
    }
    expect(phaseSection.textContent).toMatch(/Targets are cumulative/i);
  });

  it('distinguishes the stored-water reserve from ongoing replenishment', () => {
    renderPlan();
    const water = screen.getByRole('heading', { name: /water milestones/i }).closest('section').textContent;
    for (const [coverage, gallons] of [['3 days', '12 gal'], ['7 days', '28 gal'], ['14 days', '56 gal'], ['30 days', '120 gal'], ['60 days', '240 gal'], ['90 days', '360 gal']]) {
      expect(water).toContain(coverage);
      expect(water).toContain(gallons);
    }
    expect(water).toContain('initial stored-water target');
    expect(water).toContain('Add 28 gal');
    expect(water).toContain('another 64 gal beyond the 14-day reserve');
    expect(water).toContain('184 gal beyond the reserve');
    expect(water).toContain('304 gal beyond the reserve');
    expect(water).toContain('Storing all 360 gal would weigh about 3,000 lb');
    expect(screen.getByText(/14 days · replenish separately/i)).toBeTruthy();
  });

  it('renders dietary assumptions, allergy and cross-contact guidance, and source citations', () => {
    renderPlan();
    const assumptions = screen.getByRole('heading', { name: /planning assumptions & dietary exclusions/i }).closest('section').textContent;
    for (const phrase of ['milk-free and egg-free', 'Exclude lentils and jasmine rice', 'avoid chicken and turkey', 'roughly 70% familiar foods', '30% dedicated reserve', 'two-week reserve', 'first three days requiring minimal prep water']) expect(assumptions).toContain(phrase);
    const labels = screen.getByRole('link', { name: /fda allergen labeling guidance/i }).closest('label').textContent;
    for (const phrase of ['whey', 'casein', 'albumen', 'allergen statements', 'manufacturer cross-contact guidance', 'clean prep surfaces and utensils']) expect(labels).toContain(phrase);
    const citationUrls = [
      'https://www.fda.gov/food/food-allergensgluten-free-guidance-documents-regulatory-information/frequently-asked-questions-food-allergen-labeling-guidance-industry',
      'https://www.cdc.gov/water-emergency/about/how-to-create-and-store-an-emergency-water-supply.html',
      'https://www.celina-tx.gov/notifyme',
      'https://www.cdc.gov/water-emergency/about/',
      'https://ask.fsis.usda.gov/article/Will-commercially-canned-foods-last-forever',
      'https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage',
      'https://www.cdc.gov/winter-weather/safety/stay-safe-during-after-a-winter-storm-safety.html',
    ];
    const renderedLinks = [...document.querySelectorAll('a')].map((link) => link.href);
    for (const url of citationUrls) expect(renderedLinks).toContain(url);
  });

  it('renders water storage, refill and treatment instructions', () => {
    renderPlan();
    const water = screen.getByRole('heading', { name: /water milestones/i }).closest('section').textContent;
    for (const phrase of ['1 gallon per person per day', '4 gallons daily', 'sanitized food-grade containers', 'tight lids', 'replace every six months', 'away from heat, sunlight, and chemicals', 'primary refill source and a backup', 'fill and carry containers', 'water-provider alerts', 'Follow utility advisories', 'rolling boil for one minute in Celina', 'chemical contamination', 'printed treatment instructions']) expect(water).toContain(phrase);
    expect(water).toContain('Keep some in easy-to-carry containers.');
    expect(water).toContain('follow commercial bottle dates');
    expect(water).toContain('Allow extra for hot weather, pets, illness, and meals using a lot of water.');
  });

  it('renders food storage, outage and safe-cooking guidance', () => {
    renderPlan();
    const safety = screen.getByRole('heading', { name: /storage and cooking safety/i }).closest('section').textContent;
    for (const phrase of [
      'cool and dry',
      'food-grade dry-good containers',
      'sturdy shelving',
      'heavy containers low',
      'labels, dates',
      'first-in/first-out rotation',
      'Inspect cans and discard any that are bulging, leaking, heavily rusted, or deeply dented',
      'manual can opener',
      'shelf-stable meals accessible',
      'Refrigerate opened foods and cooked leftovers promptly at 40°F or below',
      '40°F or below',
      'cooler or other safe cold storage',
      'four hours without power',
      'Full freezer: about 48 hours',
      'half full: 24 hours',
      'Never taste food',
      'Keep appliance doors closed.',
      'approved camp stove outdoors, away from openings, following its operating instructions',
      'stable surface and approved fuel',
      'Never use a stove, grill, or generator indoors or in a garage',
      '20 feet from doors, windows, and vents',
      'battery-backed carbon monoxide alarms',
      'Test a week of cooking',
      'Follow dry-bean package cooking directions',
      'potable water',
      'portable battery or vehicle power',
      'outlet wattage',
      'appliance draw',
      'available energy',
      'Test a week of cooking and log fuel and water',
      'Favor quick oats, pasta, canned beans, and instant potatoes when fuel is limited',
    ]) expect(safety).toContain(phrase);
  });

  it('shows a pet supplies form for dogs and cats, food, treats, and medicine', () => {
    renderPlan();
    const section = screen.getByRole('heading', { name: /pet supplies/i }).closest('section');
    expect(section.textContent).toMatch(/track food, treats, and medicines/i);
    for (const label of ['Pet type', 'Supply type', 'Supply name', 'Amount on hand', 'Target amount', 'Unit', 'Notes (optional)', 'Expiration date (optional)']) {
      expect(screen.getByLabelText(label)).toBeTruthy();
    }
    expect(screen.getByText(/no pet supplies added yet/i)).toBeTruthy();
    expect(screen.getByLabelText('Pet type').textContent).toMatch(/Dog/);
    expect(screen.getByLabelText('Pet type').textContent).toMatch(/Cat/);
    expect(screen.getByLabelText('Supply type').textContent).toMatch(/Food.*Treats.*Medicine/);
  });

  it('creates, persists, edits, and removes a pet supply without changing checklist progress', () => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(['food-rice']));
    const { unmount } = renderPlan();
    const fill = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    fill('Pet type', 'dog');
    fill('Supply type', 'food');
    fill('Supply name', 'Emergency kibble');
    fill('Amount on hand', '10');
    fill('Target amount', '20');
    fill('Unit', 'lb');
    fill('Notes (optional)', 'Use the regular formula');
    fill('Expiration date (optional)', '2027-06-01');
    fireEvent.click(screen.getByRole('button', { name: 'Add supply' }));

    expect(screen.getByText('Emergency kibble')).toBeTruthy();
    expect(screen.getByText(/10 lb on hand.*20 lb needed/i)).toBeTruthy();
    expect(JSON.parse(localStorage.getItem(PET_STORAGE_KEY))).toHaveLength(1);
    expect(JSON.parse(localStorage.getItem(STORAGE_KEY))).toEqual(['food-rice']);
    unmount();

    renderPlan();
    fireEvent.click(screen.getByRole('button', { name: 'Edit Emergency kibble' }));
    fireEvent.change(screen.getByLabelText('Amount on hand'), { target: { value: '12' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(screen.getByText(/12 lb on hand.*20 lb needed/i)).toBeTruthy();
    expect(JSON.parse(localStorage.getItem(PET_STORAGE_KEY))[0].amountOnHand).toBe(12);

    fireEvent.click(screen.getByRole('button', { name: 'Edit Emergency kibble' }));
    fireEvent.click(screen.getByRole('button', { name: 'Remove Emergency kibble' }));
    expect(screen.getByText(/no pet supplies added yet/i)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Add supply' })).toBeTruthy();
    expect(JSON.parse(localStorage.getItem(PET_STORAGE_KEY))).toEqual([]);
  });

  it('rejects blank names, negative or non-numeric amounts, and missing units', () => {
    renderPlan();
    const submit = () => fireEvent.submit(screen.getByRole('button', { name: 'Add supply' }).closest('form'));
    fireEvent.change(screen.getByLabelText('Supply name'), { target: { value: '  ' } });
    submit();
    expect(screen.getByRole('alert').textContent).toMatch(/supply name/i);
    expect(JSON.parse(localStorage.getItem(PET_STORAGE_KEY) || '[]')).toEqual([]);

    fireEvent.change(screen.getByLabelText('Supply name'), { target: { value: 'Medicine' } });
    fireEvent.change(screen.getByLabelText('Amount on hand'), { target: { value: '-1' } });
    fireEvent.change(screen.getByLabelText('Target amount'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Unit'), { target: { value: 'tablets' } });
    submit();
    expect(screen.getByRole('alert').textContent).toMatch(/non-negative/i);

    fireEvent.change(screen.getByLabelText('Amount on hand'), { target: { value: 'not-a-number' } });
    submit();
    expect(screen.getByRole('alert').textContent).toMatch(/non-negative/i);

    fireEvent.change(screen.getByLabelText('Amount on hand'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Unit'), { target: { value: '' } });
    submit();
    expect(screen.getByRole('alert').textContent).toMatch(/unit/i);
    expect(JSON.parse(localStorage.getItem(PET_STORAGE_KEY) || '[]')).toEqual([]);
  });

  it('ignores malformed and wrong-shaped pet data and stays usable when browser storage is unavailable', () => {
    localStorage.setItem(PET_STORAGE_KEY, '{bad json');
    const { unmount } = renderPlan();
    expect(screen.getByText(/no pet supplies added yet/i)).toBeTruthy();
    unmount();

    localStorage.setItem(PET_STORAGE_KEY, JSON.stringify([{ id: 'incomplete', name: 'No amounts' }]));
    const { unmount: unmountMalformedShape } = renderPlan();
    expect(screen.getByText(/no pet supplies added yet/i)).toBeTruthy();
    unmountMalformedShape();

    const originalGetItem = Storage.prototype.getItem;
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(function (key) {
      if (key === PET_STORAGE_KEY) throw new Error('storage unavailable');
      return originalGetItem.call(this, key);
    });
    renderPlan();
    expect(screen.getByText(/no pet supplies added yet/i)).toBeTruthy();
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('storage unavailable'); });
    fireEvent.change(screen.getByLabelText('Supply name'), { target: { value: 'Cat treats' } });
    fireEvent.change(screen.getByLabelText('Amount on hand'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Target amount'), { target: { value: '3' } });
    fireEvent.change(screen.getByLabelText('Unit'), { target: { value: 'bags' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add supply' }));
    expect(screen.getByText('Cat treats')).toBeTruthy();
    expect(screen.getByRole('status').textContent).toMatch(/could not save/i);
  });
});
