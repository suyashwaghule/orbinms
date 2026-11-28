/* Portal Switcher - Managed centrally via common.js QuickPortalWidget */
if (typeof QuickPortalWidget !== 'undefined' && QuickPortalWidget.init) {
    QuickPortalWidget.init();
} else {
    document.addEventListener('DOMContentLoaded', () => {
        if (typeof QuickPortalWidget !== 'undefined' && QuickPortalWidget.init) {
            QuickPortalWidget.init();
        }
    });
}

