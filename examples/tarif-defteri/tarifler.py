RECIPES = {'mercimek çorbası': ['mercimek', 'soğan', 'havuç'], 'cacık': ['yoğurt', 'salatalık', 'nane']}


def find(ingredient):
    return [name for name, items in RECIPES.items() if ingredient in items]


if __name__ == '__main__':
    print(find('yoğurt'))
