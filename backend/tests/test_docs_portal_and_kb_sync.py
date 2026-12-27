"""Tests for Phase 5 (/portals/docs/), Phase 6 (/api/docs/context), and Phase 8 (Orbi AI KB unified docs sync)."""

from app.modules.orbi_assistant.knowledge_base import answer_knowledge_query, kb_store


def test_docs_portal_index_articles_search_and_context(app, client):
    # Ensure HTML portal serves cleanly
    page = client.get('/portals/docs/index.html')
    assert page.status_code == 200
    assert b'OrbiNMS Documentation Center' in page.data

    # 1. Index endpoint lists all 8 canonical books ordered cleanly
    idx = client.get('/api/docs/index')
    assert idx.status_code == 200
    j_idx = idx.get_json()
    assert j_idx['success'] is True
    assert j_idx['total'] >= 8
    slugs = [b['slug'] for b in j_idx['books']]
    assert slugs[0] == 'getting-started'
    assert 'vendor-setup-guides' in slugs
    assert 'troubleshooting-and-saas-admin' in slugs

    # 2. Article retrieval includes sections, markdown, and prev/next navigation
    art = client.get('/api/docs/article/vendor-setup-guides')
    assert art.status_code == 200
    book = art.get_json()['book']
    assert book['prev_book']['slug'] == 'getting-started'
    assert book['next_book']['slug'] == 'monitoring-protocols'
    assert len(book['sections']) >= 5
    assert 'SyROtech' in book['markdown']

    # 3. Search across unified docs returns relevant results with anchor links
    sr = client.get('/api/docs/search?q=MikroTik+firewall')
    assert sr.status_code == 200
    sr_json = sr.get_json()
    assert sr_json['total'] >= 1
    assert any('mikrotik' in (r['title'] + ' ' + r['snippet']).lower() for r in sr_json['results'])
    assert all(r['url'].startswith('/portals/docs/index.html') for r in sr_json['results'])

    # 4. Contextual micro-help topics resolve cleanly to canonical docs anchors
    for topic in ('olt', 'credential_vault', 'preflight', 'monitoring_modes', 'ports_firewall', 'snmp_rw', 'optical_power', 'saas_activation'):
        ctx = client.get(f'/api/docs/context/{topic}')
        assert ctx.status_code == 200, f"Context failed for {topic}"
        cj = ctx.get_json()
        assert cj['success'] is True
        assert cj['markdown']
        assert cj['full_doc_url'].startswith('/portals/docs/index.html?doc=')


def test_orbi_ai_knowledge_base_synced_with_canonical_docs():
    kb_store.reload()
    hits = kb_store.search('activation code ORBI-XXXX-XXXX')
    assert any(h.get('slug') == 'getting-started' for h in hits)

    ans = answer_knowledge_query('What does Company subscription suspended mean?')
    assert ans['analyzer_used'] == 'knowledge_base'
    assert ans['cards']
    combined = ' '.join(s for c in ans['cards'] for s in c.get('steps', []))
    assert 'Command Center' in combined or 'subscription' in combined.lower()
