import '@testing-library/jest-dom/vitest'

Element.prototype.scrollIntoView = () => {}
window.matchMedia = (query) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList
