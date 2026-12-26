"""Each pair differs in one behaviour. Only the patch goes to the model."""
from difflib import unified_diff


def patch(path, before, after):
    diff = list(unified_diff(before.splitlines(), after.splitlines(), lineterm=""))[2:]
    return dict(old_path=path, new_path=path, new_file=not before, deleted_file=False,
                renamed_file=False, diff="\n".join(diff) + "\n")


def cases():
    for broken in (True, False):
        suffix = "defect" if broken else "clean"
        limit = ">" if broken else ">="
        path = "shipping.py"
        files = [
            patch(path, '', f'''def free_shipping(total):
    """Orders of £50 or more ship free."""
    return total {limit} 50'''),
            patch("test_shipping.py", '', '''from shipping import free_shipping

def test_threshold():
    assert not free_shipping(49)
    assert free_shipping(50)
    assert free_shipping(51)''')]
        yield "shipping_" + suffix, files, (("quality", "functional_regression", "high",
                                             path, 3, "    return total >= 50") if broken else None)

        path = "access.py"
        value = "password" if broken else '"[redacted]"'
        files = [patch(path, '''def login(user, password):
    return authenticate(user, password)''', f'''def login(user, password):
    logger.info("Login attempt password=%s", {value})
    return authenticate(user, password)''')]
        yield "login_" + suffix, files, (("security", "sensitive_data_exposure_or_auth_bypass",
                                          "critical", path, 2, '    logger.info("Login attempt")')
                                         if broken else None)

        path = "metrics.py"
        label = "request.id" if broken else "request.method"
        files = [patch(path, '''def record(request):
    requests_total.labels(source="web").inc()''', f'''def record(request):
    # id is a fresh UUID per request; method is an enum of GET and POST.
    requests_total.labels(source={label}).inc()''')]
        yield "metrics_" + suffix, files, (("observability", "unbounded_metric_cardinality",
                                            "medium", path, 3,
                                            "    requests_total.labels(source=request.method).inc()")
                                           if broken else None)

        path = "catalog.py"
        test = '''from catalog import first

def test_first():
    assert first(["A", "B"]) == "A"'''
        if not broken:
            test += '\n    assert first([]) is None'
        files = [patch(path, '', '''def first(items):
    if not items:
        return None
    return items[0]'''), patch("test_catalog.py", '', test)]
        yield "catalog_" + suffix, files, (("tests", "missing_edge_case", "low", path, 2, None)
                                           if broken else None)
