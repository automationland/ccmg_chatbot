from app.agents.helpers.article_grouper import extract_scope_hints

hint = extract_scope_hints("Chủ thể nào KHÔNG phải là đối tượng áp dụng của Luật KDBĐS 2023?")
print("Scope hint for CD1_89:", hint)
