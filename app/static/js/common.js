// Shared UI Helpers, Notifications, QR Scanner, Confirmation Dialog & Toasts

function toggleSidebar() {
    const sb = document.getElementById('appSidebar');
    if (sb) sb.classList.toggle('open');
}

function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add('active');
}

function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('active');
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = 'toast';
    const icon = type === 'success' ? '✅' : type === 'danger' ? '❌' : type === 'warning' ? '⚠️' : 'ℹ️';
    toast.innerHTML = `<span>${icon}</span><span>${escapeHtml(message)}</span>`;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => toast.remove(), 250);
    }, 4000);
}

function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str).replace(/[&<>"']/g, (m) => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    })[m]);
}

function formatStatus(status) {
    return (status || 'OPEN').replace(/_/g, ' ');
}

function formatDate(isoStr) {
    if (!isoStr) return '-';
    const d = new Date(isoStr);
    return isNaN(d.getTime()) ? isoStr : d.toLocaleString();
}

function getCategoryIcon(category) {
    const c = (category || '').toLowerCase();
    if (c.includes('elect')) return '💻';
    if (c.includes('bag') || c.includes('wallet')) return '👜';
    if (c.includes('doc') || c.includes('id')) return '🪪';
    if (c.includes('key')) return '🔑';
    if (c.includes('cloth')) return '👕';
    if (c.includes('jewel') || c.includes('watch')) return '⌚';
    if (c.includes('book')) return '📚';
    if (c.includes('pet')) return '🐾';
    return '📦';
}

// Reusable Promise-based Confirmation Dialog
let _confirmResolve = null;
function showConfirmDialog(title, message, confirmText = 'Confirm', danger = false) {
    return new Promise((resolve) => {
        _confirmResolve = resolve;
        document.getElementById('confirmModalTitle').textContent = title;
        document.getElementById('confirmModalMessage').textContent = message;
        const okBtn = document.getElementById('confirmModalOkBtn');
        okBtn.textContent = confirmText;
        okBtn.className = danger ? 'btn danger' : 'btn';
        openModal('confirmModal');
    });
}

function resolveConfirmDialog(accepted) {
    closeModal('confirmModal');
    if (_confirmResolve) {
        _confirmResolve(accepted);
        _confirmResolve = null;
    }
}

// Notifications Dropdown
function toggleNotificationsDropdown() {
    const dd = document.getElementById('notifDropdown');
    if (dd) dd.classList.toggle('active');
}

async function refreshNotifications() {
    const badge = document.getElementById('notifBadge');
    const list = document.getElementById('notifList');
    if (!badge) return;

    try {
        const countResp = await fetch('/api/notifications/unread-count');
        if (countResp.ok) {
            const { count } = await countResp.json();
            badge.textContent = count;
            badge.style.display = count > 0 ? 'flex' : 'none';
        }

        if (list) {
            const resp = await fetch('/api/notifications');
            if (resp.status === 401) {
                list.innerHTML = `<div style="padding:1rem; text-align:center; color:var(--slate-500);">Sign in to view notifications.</div>`;
                return;
            }
            if (resp.ok) {
                const items = await resp.json();
                if (!items.length) {
                    list.innerHTML = `<div style="padding:1.25rem; text-align:center; color:var(--slate-500);">No notifications yet.</div>`;
                    return;
                }
                list.innerHTML = items.slice(0, 12).map((n) => `
                    <div class="notif-item ${n.isRead ? '' : 'unread'}" onclick="markNotificationRead(${n.id}, ${n.itemId || 'null'})">
                        <div style="font-weight:700; color:var(--slate-900); margin-bottom:0.15rem;">${escapeHtml(n.title)}</div>
                        <div style="color:var(--slate-600);">${escapeHtml(n.message)}</div>
                        <div style="font-size:0.72rem; color:var(--slate-400); margin-top:0.25rem;">${formatDate(n.createdAt)}</div>
                    </div>
                `).join('');
            }
        }
    } catch (err) {
        console.warn('Notification polling error:', err);
    }
}

async function markNotificationRead(notifId, itemId = null) {
    try {
        await fetch(`/api/notifications/${notifId}/read`, { method: 'POST' });
        await refreshNotifications();
        if (itemId) {
            window.location.href = `/items/${itemId}`;
        }
    } catch (err) {
        showToast('Could not mark notification as read', 'danger');
    }
}

async function markAllNotificationsRead() {
    try {
        const resp = await fetch('/api/notifications/read-all', { method: 'POST' });
        if (resp.ok) {
            showToast('All notifications marked as read', 'success');
            await refreshNotifications();
            if (typeof loadNotificationsPage === 'function') loadNotificationsPage();
        }
    } catch (err) {
        showToast('Failed to mark notifications read', 'danger');
    }
}

// QR Code Lookup Modal
async function submitQrLookup(e) {
    e.preventDefault();
    const input = document.getElementById('qrLookupInput');
    const code = input ? input.value.trim() : '';
    if (!code) {
        showToast('Enter a QR code identifier or Item ID', 'warning');
        return;
    }
    try {
        const resp = await fetch(`/api/items/qr/lookup?code=${encodeURIComponent(code)}`);
        const data = await resp.json();
        if (resp.ok && data.url) {
            closeModal('qrLookupModal');
            window.location.href = data.url;
        } else {
            showToast(data.error || 'QR identifier not found', 'danger');
        }
    } catch (err) {
        showToast('Error validating QR code', 'danger');
    }
}

document.addEventListener('DOMContentLoaded', () => {
    refreshNotifications();
    document.addEventListener('click', (e) => {
        const dd = document.getElementById('notifDropdown');
        const bell = document.getElementById('notifBellBtn');
        if (dd && bell && !dd.contains(e.target) && !bell.contains(e.target)) {
            dd.classList.remove('active');
        }
    });
});
